"""SLS-PR-01 标准接口设备适配器。"""

import time

from app.adapters.standard_api_client import StandardApiClient, StandardApiError
from app.adapters.standard_api_config import (
    STANDARD_ACTIONS,
    action_suffix,
    build_standard_client,
)
from app.devices.registry import adapter
from app.domain.adapter import ExecutionAdapter, ExecutionParams, ExecutionResult

TASK_SUCCESS_STATE = "COMPLETED"
TASK_FAILED_STATE = "FAILED"
TASK_TERMINAL_STATES = frozenset({"COMPLETED", "FAILED", "CANCELED"})
DEFAULT_POLL_INTERVAL_SECONDS = 5.0
DEFAULT_TIMEOUT_SECONDS = 3600.0

# 时钟与睡眠单独命名，测试时替换成不等待的实现
_sleep = time.sleep
_clock = time.monotonic


class StandardTaskTimeoutError(StandardApiError):
    """等待设备任务完成超时。"""


def wait_for_task(
    client: StandardApiClient,
    task_id: str,
    *,
    poll_interval_seconds: float,
    timeout_seconds: float,
    stop_on_timeout: bool,
) -> dict:
    """轮询设备任务直到进入终态。

    Args:
        client: 标准设备接口客户端。
        task_id: 设备侧任务 ID。
        poll_interval_seconds: 轮询间隔（秒）。
        timeout_seconds: 最长等待（秒）。
        stop_on_timeout: 等待超时后是否停止设备上的任务。

    Returns:
        进入终态的任务对象。

    Raises:
        StandardTaskTimeoutError: 等待设备任务完成超时。
        StandardApiError: 设备调用失败。
    """
    deadline = _clock() + max(float(timeout_seconds), 1.0)
    while True:
        task = client.get_task(task_id)
        if str(task.get("status") or "").upper() in TASK_TERMINAL_STATES:
            return task
        if _clock() >= deadline:
            if stop_on_timeout:
                try:
                    client.task_action("stop", task_id)
                except StandardApiError:
                    pass
            raise StandardTaskTimeoutError(
                f"等待设备任务完成超时（{int(timeout_seconds)} 秒）：{task_id}"
            )
        _sleep(max(float(poll_interval_seconds), 1.0))


@adapter("standard_api")
class StandardApiAdapter(ExecutionAdapter):
    """标准接口设备适配器。

    adapter_type 为 standard_api 的设备都走这里，按能力键最后一段分发给对应的设备接口。
    """

    adapter_type = "standard_api"

    def __init__(self, client_factory=None) -> None:
        """初始化适配器。

        Args:
            client_factory: 按设备标识构造客户端的函数，默认取设备实例配置；测试时可替换。
        """
        self._client_factory = client_factory or build_standard_client

    async def execute(self, params: ExecutionParams) -> ExecutionResult:
        """执行一次标准能力调用。

        Args:
            params: 执行参数。

        Returns:
            执行结果；设备调用失败或任务未成功结束时 success 为 False。
        """
        action = action_suffix(params.capability_key)
        try:
            client = self._client_factory(params.device_id)
            if action == "task_create":
                return ExecutionResult(
                    success=True,
                    data=self._create_task(client, params),
                )
            if action in ("task_start", "task_pause", "task_resume", "task_stop"):
                # 能力键的最后一段带 task_ 前缀，设备侧的控制路径是 start/pause/resume/stop
                data = client.task_action(
                    action.removeprefix("task_"),
                    self._task_id(params.config),
                )
            elif action == "task_status":
                data = client.get_task(self._task_id(params.config))
            elif action == "task_results":
                data = client.get_task_results(self._task_id(params.config))
            elif action == "task_files":
                data = client.get_task_files(self._task_id(params.config))
            elif action == "device_status":
                data = client.get_device_status()
            else:
                return ExecutionResult(
                    success=False,
                    error=f"标准接口设备不支持的能力：{params.capability_key}",
                )
            return ExecutionResult(success=True, data=data)
        except StandardApiError as exc:
            return ExecutionResult(success=False, error=exc.message)
        except (TypeError, ValueError) as exc:
            return ExecutionResult(success=False, error=f"标准接口调用参数错误：{exc}")

    async def cancel(self, run_id: str) -> bool:
        """取消运行，标准接口设备不支持按运行取消。

        Args:
            run_id: 运行标识。

        Returns:
            始终返回 False。
        """
        return False

    def supports_capability(self, capability_key: str) -> bool:
        """是否支持该能力。

        Args:
            capability_key: 能力标识。

        Returns:
            能力键最后一段是标准动作名时为 True。
        """
        return action_suffix(capability_key) in STANDARD_ACTIONS

    @staticmethod
    def _task_id(config: dict) -> str:
        """读取参数里的设备侧任务 ID。

        Args:
            config: 步骤参数。

        Returns:
            设备侧任务 ID。

        Raises:
            StandardApiError: 没有填写任务 ID。
        """
        task_id = str((config or {}).get("task_id") or "").strip()
        if not task_id:
            raise StandardApiError("缺少设备侧任务 ID（task_id）")
        return task_id


    def _create_task(self, client: StandardApiClient, params: ExecutionParams) -> dict:
        """下发设备侧任务，按配置等待其完成。

        Args:
            client: 标准设备接口客户端。
            params: 执行参数，config 是画布任务节点的参数。

        Returns:
            等待时是带结果的终态摘要；不等待时是刚创建的任务。

        Raises:
            StandardApiError: 参数不合法、设备调用失败、任务失败或等待超时。
        """
        config = params.config or {}
        task_type = str(config.get("task_type") or "").strip()
        if not task_type:
            raise StandardApiError("下发任务缺少任务类型 task_type")
        task_params = config.get("params")
        if task_params is None:
            task_params = {}
        if not isinstance(task_params, dict):
            raise StandardApiError("任务参数 params 必须是对象")
        payload: dict = {
            "client_task_id": f"{params.run_id}:{params.step_id or 'task'}",
            "task_type": task_type,
            "params": task_params,
            "auto_start": bool(config.get("auto_start", True)),
        }
        if config.get("method_id"):
            payload["method_id"] = str(config["method_id"])
        if config.get("remark"):
            payload["remark"] = str(config["remark"])
        task = client.create_task(payload)
        task_id = str(task.get("task_id") or "")
        if not task_id:
            raise StandardApiError("设备没有返回任务 ID")
        if not bool(config.get("wait_until_done", True)):
            return {
                "task_id": task_id,
                "status": str(task.get("status") or ""),
                "task": task,
            }
        final = wait_for_task(
            client,
            task_id,
            poll_interval_seconds=float(
                config.get("poll_interval_seconds") or DEFAULT_POLL_INTERVAL_SECONDS
            ),
            timeout_seconds=float(
                config.get("timeout_seconds") or DEFAULT_TIMEOUT_SECONDS
            ),
            stop_on_timeout=bool(config.get("stop_on_timeout", True)),
        )
        status = str(final.get("status") or "").upper()
        if status != TASK_SUCCESS_STATE:
            error = final.get("error")
            reason = (
                str(error.get("message") or "")
                if isinstance(error, dict)
                else str(error or "")
            )
            label = "失败" if status == TASK_FAILED_STATE else "被取消"
            raise StandardApiError(
                f"设备任务{label}：{reason or status}"
            )
        result: dict = {
            "task_id": task_id,
            "status": status,
            "progress": final.get("progress"),
        }
        if final.get("result_ready"):
            try:
                result["result"] = client.get_task_results(task_id)
            except StandardApiError as exc:
                result["result_error"] = exc.message
        return result

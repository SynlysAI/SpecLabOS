"""任务管理器：任务状态机、幂等与每台设备串行执行。"""

import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from jsonschema import Draft202012Validator

from app.device_gateway.device_base import Device, TaskContext, TaskTypeSpec, run_stop_callbacks
from app.device_gateway.envelope import now_text
from app.device_gateway.errors import DeviceError, DeviceUnreachable, TaskCanceled
from app.device_gateway.store import TaskStore

logger = logging.getLogger(__name__)

TERMINAL_STATES: frozenset[str] = frozenset({"COMPLETED", "FAILED", "CANCELED"})
RESTART_ERROR: dict[str, str] = {"code": "E-GATEWAY-01", "message": "网关重启，任务被中断"}
CANCELED_ERROR: dict[str, str] = {"code": "E-CANCELED", "message": "任务被停止"}
UNREACHABLE_ERROR_CODE = "E-UNREACHABLE"
PACKAGE_ERROR_CODE = "E-GATEWAY-02"
SHUTDOWN_WAIT_SECONDS = 5.0


class TaskError(Exception):
    """任务接口按标准业务码返回的错误。"""

    def __init__(self, message: str, *, code: int) -> None:
        """初始化任务错误。

        Args:
            message: 面向用户的中文说明。
            code: 标准业务码。
        """
        super().__init__(message)
        self.message = message
        self.code = code


def public_task(record: dict[str, Any]) -> dict[str, Any]:
    """把账本里的任务记录整理成标准 4.5 节的任务对象。

    去掉内部字段 device_id 与结果本体 result。

    Args:
        record: 账本记录。

    Returns:
        任务对象。
    """
    return {
        "task_id": record["task_id"],
        "client_task_id": record.get("client_task_id"),
        "task_type": record["task_type"],
        "status": record["status"],
        "progress": int(record.get("progress") or 0),
        "step": record.get("step") or "",
        "eta": None,
        "params": record.get("params") or {},
        "error": record.get("error"),
        "created_at": record["created_at"],
        "started_at": record.get("started_at"),
        "ended_at": record.get("ended_at"),
        "result_ready": bool(record.get("result_ready")),
    }


class TaskManager:
    """管理所有设备的任务：创建、启动、停止、查询，以及每台设备串行执行。"""

    def __init__(self, store: TaskStore) -> None:
        """初始化任务管理器。

        Args:
            store: 任务账本。
        """
        self._store = store
        self._lock = threading.RLock()
        # 设备标识 → 正在执行的任务 ID
        self._running: dict[str, str] = {}
        # 任务 ID → 任务上下文
        self._contexts: dict[str, TaskContext] = {}
        # 任务 ID → 工作线程
        self._threads: dict[str, threading.Thread] = {}

    def create_task(self, device: Device, payload: dict[str, Any]) -> dict[str, Any]:
        """校验并创建任务。

        Args:
            device: 设备。
            payload: 下发任务的请求体，含 task_type、params、auto_start、client_task_id。

        Returns:
            任务对象。

        Raises:
            TaskError: 任务类型或参数不合法（40001），或设备忙（41002）。
        """
        task_type = str(payload.get("task_type") or "").strip()
        spec = device.task_types().get(task_type)
        if spec is None:
            raise TaskError(f"不支持的任务类型：{task_type or '（空）'}", code=40001)
        params = payload.get("params")
        if params is None:
            params = {}
        if not isinstance(params, dict):
            raise TaskError("任务参数不合法：params 必须是对象", code=40001)
        self._validate_params(spec, params)
        auto_start = payload.get("auto_start", False)
        if not isinstance(auto_start, bool):
            raise TaskError("任务参数不合法：auto_start 必须是布尔值", code=40001)
        client_task_id = str(payload.get("client_task_id") or "").strip() or None
        with self._lock:
            if client_task_id:
                existing = self._store.find_by_client_task_id(
                    device.device_id, client_task_id
                )
                if existing is not None:
                    return public_task(existing)
            self._assert_not_busy(device)
            record = {
                "task_id": f"T-{uuid4().hex[:12].upper()}",
                "device_id": device.device_id,
                "client_task_id": client_task_id,
                "task_type": task_type,
                "status": "RUNNING" if auto_start else "CREATED",
                "progress": 0,
                "step": "",
                "params": params,
                "error": None,
                "result": None,
                "result_ready": False,
                "created_at": now_text(),
                "started_at": now_text() if auto_start else None,
                "ended_at": None,
            }
            self._store.insert(record)
            if auto_start:
                self._launch(device, record, spec)
        return public_task(self._store.get(record["task_id"]) or record)

    def start_task(self, device: Device, task_id: str) -> dict[str, Any]:
        """启动一个还没开始的任务；已在执行的原样返回。

        Args:
            device: 设备。
            task_id: 任务 ID。

        Returns:
            任务对象。

        Raises:
            TaskError: 任务不存在（40401）、已是终态（40901）或设备忙（41002）。
        """
        with self._lock:
            record = self._get_record(device, task_id)
            if record["status"] in TERMINAL_STATES:
                raise TaskError(
                    f"状态冲突：任务已是终态 {record['status']}，不能启动", code=40901
                )
            if record["status"] == "RUNNING":
                return public_task(record)
            self._assert_not_busy(device)
            spec = device.task_types().get(record["task_type"])
            if spec is None:
                raise TaskError(
                    f"设备已不再支持任务类型 {record['task_type']}", code=50001
                )
            started_at = now_text()
            self._store.update(task_id, status="RUNNING", started_at=started_at)
            record.update(status="RUNNING", started_at=started_at)
            self._launch(device, record, spec)
        return public_task(record)

    def stop_task(self, device: Device, task_id: str) -> dict[str, Any]:
        """停止一个未结束的任务。

        还没启动的任务立即记为 CANCELED。执行中的任务发出停止请求后立即返回，
        不等设备真正停下；任务方法退出后才落为 CANCELED，如果它在停止生效前已经
        正常结束，就保持原来的终态。

        Args:
            device: 设备。
            task_id: 任务 ID。

        Returns:
            停止请求发出时的任务对象。

        Raises:
            TaskError: 任务不存在（40401）或已是终态（40901）。
        """
        with self._lock:
            record = self._get_record(device, task_id)
            if record["status"] in TERMINAL_STATES:
                raise TaskError(
                    f"状态冲突：任务已是终态 {record['status']}，不能停止", code=40901
                )
            if record["status"] == "CREATED":
                self._finish(
                    task_id,
                    status="CANCELED",
                    ended_at=now_text(),
                    error=dict(CANCELED_ERROR),
                )
                return public_task(self._store.get(task_id) or record)
            context = self._contexts.get(task_id)
            if context is not None:
                self._store.update(task_id, step="停止中")
                record["step"] = "停止中"
        if context is not None:
            callbacks = context.take_cancel()
            if callbacks:
                # 在独立线程里执行停止函数：它可能要调厂商接口，不能拖住停止接口
                threading.Thread(
                    target=run_stop_callbacks,
                    args=(callbacks,),
                    name=f"stop-{device.device_id}-{task_id}",
                    daemon=True,
                ).start()
        return public_task(record)

    def get_task(self, device: Device, task_id: str) -> dict[str, Any]:
        """返回任务对象。

        Args:
            device: 设备。
            task_id: 任务 ID。

        Returns:
            任务对象。

        Raises:
            TaskError: 任务不存在（40401）。
        """
        return public_task(self._get_record(device, task_id))

    def list_tasks(
        self,
        device: Device,
        *,
        status: str | None = None,
        task_type: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        """分页列出设备的任务，最新的在前。

        Args:
            device: 设备。
            status: 按状态过滤。
            task_type: 按任务类型过滤。
            page: 页码，从 1 开始。
            page_size: 每页条数。

        Returns:
            （任务对象列表，总数）。
        """
        records, total = self._store.list_tasks(
            device.device_id,
            status=status,
            task_type=task_type,
            page=page,
            page_size=page_size,
        )
        return [public_task(record) for record in records], total

    def get_results(self, device: Device, task_id: str) -> dict[str, Any]:
        """返回任务结果，结构见标准 4.6 节。

        Args:
            device: 设备。
            task_id: 任务 ID。

        Returns:
            含 task_id、status、metrics、data、file_ids 的字典。

        Raises:
            TaskError: 任务不存在（40401），或任务未结束、结果未就绪（40901）。
        """
        record = self._get_record(device, task_id)
        if record["status"] not in TERMINAL_STATES or not record.get("result_ready"):
            raise TaskError("状态冲突：任务结果尚未就绪", code=40901)
        result = record.get("result")
        if result is None:
            data: dict[str, Any] = {}
        elif isinstance(result, dict):
            data = result
        else:
            # 标准要求数据部分是对象；设备包返回了别的类型时包一层
            data = {"value": result}
        task = public_task(record)
        return {
            "task_id": task_id,
            "status": record["status"],
            "metrics": [],
            "data": data,
            "file_ids": [str(item["file_id"]) for item in self.list_files(device, task)],
        }

    def list_files(self, device: Device, task: dict[str, Any]) -> list[dict[str, Any]]:
        """返回任务的结果文件清单。

        Args:
            device: 设备。
            task: 任务对象。

        Returns:
            含有效 file_id 的文件对象列表。

        Raises:
            TaskError: 设备不可达（50001）、设备侧业务错误（42001）或其它未预期错误（50001）。
        """
        try:
            files = device.list_files(task)
        except DeviceUnreachable as exc:
            raise TaskError(exc.message, code=50001) from exc
        except DeviceError as exc:
            raise TaskError(exc.message, code=42001) from exc
        except Exception:  # noqa: BLE001 - 设备包的异常转成标准错误码
            logger.exception("设备 %s 读取任务 %s 的文件清单出错", device.device_id, task.get("task_id"))
            raise TaskError("读取任务文件清单失败", code=50001) from None
        return [
            item
            for item in files or []
            if isinstance(item, dict)
            and item.get("file_id") is not None
            and str(item.get("file_id")).strip()
        ]

    def recover_after_restart(self) -> int:
        """把上次进程遗留的未结束任务标为失败，并注明原因。

        Returns:
            被标记的任务数。
        """
        recovered = self._store.unfinished_tasks()
        for record in recovered:
            self._finish(
                record["task_id"],
                status="FAILED",
                ended_at=now_text(),
                error=dict(RESTART_ERROR),
            )
        return len(recovered)

    def cleanup(self, retention_days: int) -> int:
        """删除超过保留天数的已结束任务。

        Args:
            retention_days: 保留天数。

        Returns:
            删除的条数。
        """
        cutoff = (
            datetime.now(timezone.utc) - timedelta(days=retention_days)
        ).isoformat(timespec="seconds")
        return self._store.delete_finished_before(cutoff)

    def current_task_id(self, device_id: str) -> str | None:
        """返回设备正在执行的任务 ID。

        Args:
            device_id: 设备标识。

        Returns:
            任务 ID；没有任务在执行时为 None。
        """
        with self._lock:
            return self._running.get(device_id)

    def shutdown(self, wait_seconds: float = SHUTDOWN_WAIT_SECONDS) -> None:
        """先对在跑的任务发停止请求，再等待任务线程结束。

        等不到的不强杀：它们由下次启动时的 recover_after_restart 标为失败。

        Args:
            wait_seconds: 所有线程共用的最长等待秒数。
        """
        with self._lock:
            contexts = list(self._contexts.values())
            threads = list(self._threads.values())
        callbacks = []
        for context in contexts:
            callbacks.extend(context.take_cancel())
        if callbacks:
            # 在独立线程里统一执行停止函数，避免单个慢设备拖住停机等待时限
            threading.Thread(
                target=run_stop_callbacks,
                args=(callbacks,),
                name="task-shutdown-stop",
                daemon=True,
            ).start()
        deadline = time.monotonic() + max(float(wait_seconds), 0.0)
        for thread in threads:
            thread.join(timeout=max(deadline - time.monotonic(), 0.0))

    @staticmethod
    def _validate_params(spec: TaskTypeSpec, params: dict[str, Any]) -> None:
        """按任务类型的参数定义做完整校验。

        Args:
            spec: 任务类型。
            params: 任务参数。

        Raises:
            TaskError: 参数不符合定义（40001），说明是中文并点出参数名。
        """
        required = spec.params_schema.get("required") or []
        missing = [str(name) for name in required if name not in params]
        if missing:
            raise TaskError(
                f"任务参数不合法：缺少必填参数 {', '.join(missing)}", code=40001
            )
        errors = sorted(
            Draft202012Validator(spec.params_schema).iter_errors(params),
            key=lambda error: str(list(error.absolute_path)),
        )
        if not errors:
            return
        first = errors[0]
        path = ".".join(str(part) for part in first.absolute_path) or "params"
        if first.validator == "type":
            expected = first.validator_value
            if not isinstance(expected, list):
                expected = [expected]
            raise TaskError(
                f"任务参数不合法：{path} 应为 {' 或 '.join(map(str, expected))}", code=40001
            )
        if first.validator == "enum":
            choices = ", ".join(map(str, first.validator_value or []))
            raise TaskError(f"任务参数不合法：{path} 只能取 {choices}", code=40001)
        raise TaskError(f"任务参数不合法：{path} {first.message}", code=40001)

    def _assert_not_busy(self, device: Device) -> None:
        """设备有任务在执行时拒绝。调用方需已持有 self._lock。

        Args:
            device: 设备。

        Raises:
            TaskError: 设备忙（41002）。
        """
        running = self._running.get(device.device_id)
        if running is not None:
            raise TaskError(
                f"设备正在执行任务 {running}，不能同时执行多个任务", code=41002
            )

    def _finish(self, task_id: str, **fields: Any) -> None:
        """写入任务的终态，并把结果标记为就绪。

        Args:
            task_id: 任务 ID。

        Raises:
            ValueError: 出现了账本不支持的列，说明调用方传错了字段。
        """
        self._store.update(task_id, result_ready=True, **fields)

    def _get_record(self, device: Device, task_id: str) -> dict[str, Any]:
        """取属于这台设备的任务记录。

        Args:
            device: 设备。
            task_id: 任务 ID。

        Returns:
            账本记录。

        Raises:
            TaskError: 任务不存在，或不属于这台设备（40401）。
        """
        record = self._store.get(task_id)
        if record is None or record.get("device_id") != device.device_id:
            raise TaskError(f"任务不存在：{task_id}", code=40401)
        return record

    def _launch(
        self, device: Device, record: dict[str, Any], spec: TaskTypeSpec
    ) -> None:
        """为任务起工作线程。调用方需已持有 self._lock。

        Args:
            device: 设备。
            record: 账本记录。
            spec: 任务类型。
        """
        task_id = record["task_id"]
        context = TaskContext(
            task_id,
            dict(record.get("params") or {}),
            on_progress=lambda progress, step: self._store.update(
                task_id, progress=progress, step=step
            ),
        )
        thread = threading.Thread(
            target=self._run_task,
            args=(device, task_id, spec, context),
            name=f"task-{device.device_id}-{task_id}",
            daemon=True,
        )
        self._contexts[task_id] = context
        self._threads[task_id] = thread
        self._running[device.device_id] = task_id
        thread.start()

    def _run_task(
        self,
        device: Device,
        task_id: str,
        spec: TaskTypeSpec,
        context: TaskContext,
    ) -> None:
        """在工作线程里执行任务方法，并把结果写成终态。

        任务方法正常返回记为 COMPLETED；抛 TaskCanceled 记为 CANCELED；
        抛 DeviceError、DeviceUnreachable 或其它任何异常记为 FAILED 并带上原因。
        内存表（正在执行、上下文、线程）的清理由 finally 保证，任务出任何情况
        都不会把设备一直判忙；写终态失败只记日志，账本里这条仍是未结束，
        由下次启动时的 recover_after_restart 标为失败。

        Args:
            device: 设备。
            task_id: 任务 ID。
            spec: 任务类型。
            context: 任务上下文。
        """
        try:
            data = spec.run(context.params, context)
            status, error = "COMPLETED", None
        except TaskCanceled:
            status, error, data = "CANCELED", dict(CANCELED_ERROR), None
        except DeviceError as exc:
            status, error, data = "FAILED", {"code": exc.code, "message": exc.message}, None
        except DeviceUnreachable as exc:
            status, error, data = (
                "FAILED",
                {"code": UNREACHABLE_ERROR_CODE, "message": exc.message},
                None,
            )
        except Exception as exc:  # noqa: BLE001 - 设备包的任何异常都不能拖垮网关
            logger.exception("设备 %s 的任务 %s 执行出错", device.device_id, task_id)
            status, error, data = (
                "FAILED",
                {"code": PACKAGE_ERROR_CODE, "message": f"设备包执行出错：{exc}"},
                None,
            )
        except BaseException as exc:  # noqa: BLE001 - 设备包在工作线程里抛出的任何东西都要落成终态
            logger.exception("设备 %s 的任务 %s 执行出错", device.device_id, task_id)
            status, error, data = (
                "FAILED",
                {"code": PACKAGE_ERROR_CODE, "message": f"设备包执行出错：{exc}"},
                None,
            )
        with self._lock:
            try:
                fields: dict[str, Any] = {
                    "status": status,
                    "step": "",
                    "ended_at": now_text(),
                    "error": error,
                    "result": data,
                }
                if status == "COMPLETED":
                    fields["progress"] = 100
                self._finish(task_id, **fields)
            except Exception:  # noqa: BLE001 - 写终态失败不能挡住内存表清理
                logger.exception("任务 %s 写终态失败，将由下次启动时标记为失败", task_id)
            finally:
                if self._running.get(device.device_id) == task_id:
                    self._running.pop(device.device_id)
                self._contexts.pop(task_id, None)
                self._threads.pop(task_id, None)

"""顺序工作流运行器。"""

import asyncio
import logging
import math
import time
from typing import Any

from app.adapters.adapter_service import AdapterService
from app.domain.adapter import ExecutionParams
from app.domain.enums import StepRunStatus
from app.domain.run_event import RunEventType
from app.domain.step_params import (
    BUILTIN_WAIT_ACTION,
    StepParamReferenceError,
    resolve_step_params,
)
from app.runners.device_lock_manager import DeviceLockManager
from app.services.event_bus import EventBus


logger = logging.getLogger(__name__)

# 内置等待步骤一次最多等多久
MAX_WAIT_SECONDS = 86400


class WorkflowRunner:
    """按步骤顺序执行工作流。"""

    def __init__(
        self,
        lock_manager: DeviceLockManager,
        adapter_service: AdapterService,
        event_bus: EventBus | None = None,
    ) -> None:
        """初始化工作流运行器。

        Args:
            lock_manager: 设备锁管理器。
            adapter_service: 适配器服务。
            event_bus: 事件总线（可选）。
        """
        self._lock_manager = lock_manager
        self._adapter_service = adapter_service
        self._event_bus = event_bus

    def run_step(
        self,
        run_id: str,
        step: dict[str, Any],
        previous_results: dict[str, dict] | None = None,
    ) -> tuple[StepRunStatus, dict[str, Any]]:
        """执行单个工作流步骤。

        Args:
            run_id: 工作流运行标识。
            step: 工作流步骤定义。
            previous_results: 前面已完成步骤的结果，键是步骤 ID，用来解析参数引用。

        Returns:
            步骤执行状态与执行结果。
        """
        device_key = step["device_key"]
        action_key = step["action_key"]
        step_id = step["step_id"]

        if action_key == BUILTIN_WAIT_ACTION:
            try:
                params = resolve_step_params(step.get("params", {}), previous_results or {})
            except StepParamReferenceError as exc:
                payload = {"error": str(exc)}
                self._emit(
                    run_id,
                    RunEventType.STEP_FAILED,
                    step_key=step_id,
                    payload=payload,
                    message="等待步骤的参数引用无法解析",
                )
                return StepRunStatus.FAILED, payload
            return self._run_wait_step(run_id, step_id, params)

        if not self._lock_manager.acquire(device_key, run_id):
            self._emit(
                run_id,
                RunEventType.STEP_FAILED,
                step_key=step_id,
                device_id=device_key,
                message=f"设备 {device_key} 锁获取失败",
            )
            return StepRunStatus.WAITING_DEVICE, {}

        try:
            self._emit(
                run_id,
                RunEventType.STEP_STARTED,
                step_key=step_id,
                device_id=device_key,
                message=f"开始执行 {action_key}",
            )
            try:
                params = resolve_step_params(step.get("params", {}), previous_results or {})
            except StepParamReferenceError as exc:
                payload = {"error": str(exc)}
                self._emit(
                    run_id,
                    RunEventType.STEP_FAILED,
                    step_key=step_id,
                    device_id=device_key,
                    payload=payload,
                    message=f"步骤 {action_key} 的参数引用无法解析",
                )
                return StepRunStatus.FAILED, payload
            result = asyncio.run(self._adapter_service.execute(
                ExecutionParams(
                    run_id=run_id,
                    device_id=device_key,
                    capability_key=action_key,
                    config=params,
                    confirm_params=step.get("confirm_params", {}),
                    step_id=step_id,
                )
            ))
            if result.success:
                self._emit(
                    run_id,
                    RunEventType.STEP_COMPLETED,
                    step_key=step_id,
                    device_id=device_key,
                    payload=result.data,
                    message=f"步骤 {action_key} 执行成功",
                )
                return StepRunStatus.SUCCESS, result.data

            payload = {"error": result.error or "执行失败"}
            self._emit(
                run_id,
                RunEventType.STEP_FAILED,
                step_key=step_id,
                device_id=device_key,
                payload=payload,
                message=f"步骤 {action_key} 执行失败: {payload['error']}",
            )
            return StepRunStatus.FAILED, payload
        except Exception as exc:  # noqa: BLE001
            payload = {"error": str(exc), "error_type": exc.__class__.__name__}
            self._emit(
                run_id,
                RunEventType.STEP_FAILED,
                step_key=step_id,
                device_id=device_key,
                payload=payload,
                message=f"步骤 {action_key} 异常: {exc}",
            )
            return StepRunStatus.FAILED, payload
        finally:
            self._lock_manager.release(device_key, run_id)

    def _run_wait_step(
        self,
        run_id: str,
        step_id: str,
        params: dict[str, Any],
    ) -> tuple[StepRunStatus, dict[str, Any]]:
        """执行内置的等待步骤：只计时，不占设备锁，也不走适配器。

        Args:
            run_id: 工作流运行标识。
            step_id: 步骤标识。
            params: 步骤参数，wait_seconds 是等待时长。

        Returns:
            成功时是成功状态与实际等待的秒数；时长缺失或不合法时是失败状态与原因。
        """
        raw = params.get("wait_seconds")
        try:
            wait_seconds = float(raw) if raw is not None else float("nan")
        except (TypeError, ValueError):
            wait_seconds = float("nan")
        if not math.isfinite(wait_seconds) or wait_seconds < 0:
            payload = {
                "error": (
                    f"等待步骤的 wait_seconds 不合法：{raw!r}，"
                    "需要是不小于 0 的秒数"
                )
            }
            self._emit(
                run_id,
                RunEventType.STEP_FAILED,
                step_key=step_id,
                payload=payload,
                message="等待步骤的等待时长不合法",
            )
            return StepRunStatus.FAILED, payload
        wait_seconds = min(wait_seconds, MAX_WAIT_SECONDS)
        self._emit(
            run_id,
            RunEventType.STEP_STARTED,
            step_key=step_id,
            message=f"等待 {wait_seconds} 秒",
        )
        if wait_seconds > 0:
            time.sleep(wait_seconds)
        self._emit(
            run_id,
            RunEventType.STEP_COMPLETED,
            step_key=step_id,
            payload={"waited_seconds": wait_seconds},
        )
        return StepRunStatus.SUCCESS, {"waited_seconds": wait_seconds}

    def _emit(self, run_id: str, event_type: RunEventType, **kwargs) -> None:
        """发布事件（事件总线异常不阻断主流程）。

        Args:
            run_id: 运行标识。
            event_type: 事件类型。
            **kwargs: 其他事件参数。
        """
        if self._event_bus is None:
            return
        try:
            self._event_bus.emit(run_id, event_type, **kwargs)
        except Exception:  # noqa: BLE001
            logger.warning("运行事件写入失败: %s", event_type, exc_info=True)

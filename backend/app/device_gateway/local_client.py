"""进程内标准设备客户端：直接调用内置设备网关，免去本地 HTTP 环回。"""

import logging
import threading
from dataclasses import replace
from typing import Any, Callable

from app.adapters.standard_api_client import (
    BUSINESS_CODE_MESSAGES,
    StandardApiConfig,
    StandardApiError,
)
from app.device_gateway.device_base import Device
from app.device_gateway.envelope import ApiError, HTTP_STATUS_BY_CODE
from app.device_gateway.errors import DeviceError, DeviceUnreachable
from app.device_gateway.loader import LoadedDevice
from app.device_gateway.routes import _device_status
from app.device_gateway.tasks import TaskError, TaskManager

logger = logging.getLogger(__name__)

_REGISTRY_LOCK = threading.RLock()
_INPROCESS_DEVICES: dict[str, tuple[LoadedDevice, TaskManager]] = {}


def register_inprocess_device(loaded: LoadedDevice, manager: TaskManager) -> None:
    """登记一台由内置网关托管的设备。

    Args:
        loaded: 加载好的设备实例。
        manager: 对应的任务管理器。
    """
    with _REGISTRY_LOCK:
        _INPROCESS_DEVICES[loaded.device.device_id] = (loaded, manager)


def unregister_inprocess_device(device_id: str) -> None:
    """注销一台进程内托管设备。

    Args:
        device_id: 设备标识。
    """
    with _REGISTRY_LOCK:
        _INPROCESS_DEVICES.pop(device_id, None)


def clear_inprocess_devices() -> None:
    """清空所有进程内托管设备登记。"""
    with _REGISTRY_LOCK:
        _INPROCESS_DEVICES.clear()


def get_inprocess_client(device_id: str) -> "InProcessGatewayClient | None":
    """为内置网关托管的设备构造进程内标准客户端。

    Args:
        device_id: 设备标识。

    Returns:
        进程内客户端；该设备不在内置网关托管范围内时返回 None。
    """
    with _REGISTRY_LOCK:
        entry = _INPROCESS_DEVICES.get(device_id)
    if entry is None:
        return None
    loaded, manager = entry
    return InProcessGatewayClient(
        loaded.device,
        manager,
        timeout_seconds=loaded.instance.timeout_seconds,
    )


class InProcessGatewayClient:
    """与 StandardApiClient 接口完全一致的进程内客户端。

    平台侧适配器、能力目录、状态探测与通用任务接口统一通过此客户端调用内置设备包，
    直接执行设备包和 TaskManager，无需启动独立 HTTP 服务。
    """

    def __init__(
        self,
        device: Device,
        manager: TaskManager,
        *,
        timeout_seconds: float = 30.0,
    ) -> None:
        """初始化进程内客户端。

        Args:
            device: 设备包实例。
            manager: 任务管理器。
            timeout_seconds: 默认超时时间（秒）。
        """
        self._device = device
        self._manager = manager
        self._config = StandardApiConfig(
            base_url=f"inprocess://device-gateway/devices/{device.device_id}",
            timeout_seconds=timeout_seconds,
        )

    @property
    def config(self) -> StandardApiConfig:
        """连接配置对象。"""
        return self._config

    @staticmethod
    def _wrap_error(code: int, message: str) -> StandardApiError:
        """按标准客户端一致的口径构造 StandardApiError。

        Args:
            code: 标准业务码。
            message: 原始说明。

        Returns:
            带业务码和对应 HTTP 状态码的 StandardApiError。
        """
        label = BUSINESS_CODE_MESSAGES.get(code, "设备返回错误")
        detail = f"{label}：{message}" if message else label
        return StandardApiError(
            detail,
            code=code,
            http_status=HTTP_STATUS_BY_CODE.get(code, 500),
        )

    def with_timeout(self, timeout_seconds: float) -> "InProcessGatewayClient":
        """返回只调整了超时配置的新客户端副本。

        Args:
            timeout_seconds: 单次调用超时时间（秒）。

        Returns:
            新的进程内客户端。
        """
        client = InProcessGatewayClient(
            self._device,
            self._manager,
            timeout_seconds=timeout_seconds,
        )
        client._config = replace(self._config, timeout_seconds=timeout_seconds)
        return client

    def get_device_info(self) -> dict:
        """读取设备信息与任务类型声明。"""
        return self._call_device("读取设备信息", self._device.get_info)

    def get_device_status(self) -> dict:
        """读取设备实时工作状态。"""
        return self._call_device(
            "读取设备状态",
            lambda: _device_status(self._device, self._manager),
        )

    def create_task(self, payload: dict) -> dict:
        """校验并创建任务。

        Args:
            payload: 任务创建请求体。

        Returns:
            标准任务对象。
        """
        return self._call_manager(self._manager.create_task, self._device, payload)

    def get_task(self, task_id: str) -> dict:
        """读取任务详情。

        Args:
            task_id: 任务 ID。

        Returns:
            标准任务对象。
        """
        return self._call_manager(self._manager.get_task, self._device, task_id)

    def task_action(self, action: str, task_id: str) -> dict:
        """控制任务（支持 start、stop）。

        Args:
            action: 动作名称，如 start、stop、pause、resume。
            task_id: 任务 ID。

        Returns:
            更新后的任务对象。
        """
        normalized = str(action or "").strip().lower()
        if normalized == "start":
            return self._call_manager(self._manager.start_task, self._device, task_id)
        if normalized == "stop":
            return self._call_manager(self._manager.stop_task, self._device, task_id)
        raise self._wrap_error(41001, f"设备不支持该能力：{normalized or action}")

    def get_task_results(self, task_id: str) -> dict:
        """读取任务结果。

        Args:
            task_id: 任务 ID。

        Returns:
            标准结果对象。
        """
        return self._call_manager(self._manager.get_results, self._device, task_id)

    def get_task_files(self, task_id: str) -> dict:
        """读取任务结果文件清单。

        Args:
            task_id: 任务 ID。

        Returns:
            含 items、page、page_size、total 的字典。
        """
        task = self._call_manager(self._manager.get_task, self._device, task_id)
        items = self._call_manager(self._manager.list_files, self._device, task)
        return {
            "items": items,
            "page": 1,
            "page_size": len(items),
            "total": len(items),
        }

    def _call_manager(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """调用 TaskManager 并把 TaskError 转成 StandardApiError。

        Args:
            fn: TaskManager 方法。
            args: 位置参数。
            kwargs: 关键字参数。

        Returns:
            方法返回值。
        """
        try:
            return fn(*args, **kwargs)
        except TaskError as exc:
            raise self._wrap_error(exc.code, exc.message) from exc

    def _call_device(self, action: str, fn: Callable[[], Any]) -> Any:
        """调用设备包方法并把网关异常统一映射成 StandardApiError。

        Args:
            action: 动作说明。
            fn: 无参调用函数。

        Returns:
            调用返回值。
        """
        try:
            return fn()
        except ApiError as exc:
            raise self._wrap_error(exc.code, exc.message) from exc
        except DeviceUnreachable as exc:
            raise self._wrap_error(50001, exc.message) from exc
        except DeviceError as exc:
            raise self._wrap_error(42001, exc.message) from exc
        except Exception as exc:  # noqa: BLE001
            logger.exception("内置设备 %s %s出错", self._device.device_id, action)
            raise self._wrap_error(50001, f"{action}时设备包出错") from exc

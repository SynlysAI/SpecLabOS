"""标准接入设备的配置登记与客户端构造。"""

import os
from dataclasses import dataclass

from app.adapters.standard_api_client import (
    StandardApiClient,
    StandardApiConfig,
    StandardApiError,
)
from app.core.config import get_settings

STANDARD_ADAPTER_TYPE = "standard_api"
DEFAULT_TIMEOUT_SECONDS = 30.0

STANDARD_ACTIONS: tuple[str, ...] = (
    "task_create",
    "task_start",
    "task_pause",
    "task_resume",
    "task_stop",
    "task_status",
    "task_results",
    "task_files",
    "device_status",
)


@dataclass(frozen=True)
class StandardDeviceSpec:
    """标准接口设备的接入信息。"""

    device_id: str
    vendor: str
    category: str
    auth_type: str = "bearer"
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS


_STANDARD_DEVICES: dict[str, StandardDeviceSpec] = {}


def register_standard_device(spec: StandardDeviceSpec) -> None:
    """登记一台标准接口设备。

    Args:
        spec: 接入信息。
    """
    _STANDARD_DEVICES[spec.device_id] = spec


def unregister_standard_device(device_id: str) -> None:
    """注销一台标准接口设备，测试清理用。

    Args:
        device_id: 设备标识。
    """
    _STANDARD_DEVICES.pop(device_id, None)


def get_standard_device_spec(device_id: str) -> StandardDeviceSpec | None:
    """读取标准接口设备的接入信息。

    Args:
        device_id: 设备标识。

    Returns:
        接入信息；没有登记时为 None。
    """
    return _STANDARD_DEVICES.get(device_id)


def is_standard_device(device_id: str) -> bool:
    """判断设备是否按标准接口接入。

    Args:
        device_id: 设备标识。

    Returns:
        是标准接口设备时为 True。
    """
    return device_id in _STANDARD_DEVICES


def action_suffix(capability_key: str) -> str:
    """取能力键的最后一段，即标准动作名。

    Args:
        capability_key: 能力键，形如 demo.task_create。

    Returns:
        标准动作名，如 task_create。
    """
    return capability_key.rsplit(".", 1)[-1]


def build_standard_client(
    device_id: str,
    requester=None,
) -> StandardApiClient:
    """为标准接口设备构造接口客户端。

    由内置设备网关托管的设备直接返回进程内客户端（零 HTTP 环回）；
    直连外部标准设备时，地址取设备实例配置的 endpoints.base_url，
    令牌取 endpoints.auth_token_env 指向的环境变量。

    Args:
        device_id: 设备标识。
        requester: 替换默认 HTTP 请求函数，测试用。

    Returns:
        标准设备接口客户端（进程内客户端或 HTTP 客户端）。

    Raises:
        StandardApiError: 设备不是标准接口设备，或者外部设备没有配置接口地址。
    """
    spec = get_standard_device_spec(device_id)
    if spec is None:
        raise StandardApiError(f"设备 {device_id} 不是标准接口设备")
    if requester is None:
        from app.device_gateway.local_client import get_inprocess_client

        inprocess_client = get_inprocess_client(device_id)
        if inprocess_client is not None:
            return inprocess_client
    item = get_settings().devices.items.get(device_id)
    endpoints = dict(getattr(item, "endpoints", None) or {})
    base_url = str(endpoints.get("base_url") or "").strip()
    if not base_url:
        raise StandardApiError(f"设备 {device_id} 未配置接口地址 base_url")
    token = ""
    token_env = str(endpoints.get("auth_token_env") or "").strip()
    if token_env:
        token = os.environ.get(token_env, "").strip()
    config = StandardApiConfig(
        base_url=base_url,
        token=token,
        auth_type=spec.auth_type,
        timeout_seconds=spec.timeout_seconds,
    )
    if requester is not None:
        return StandardApiClient(config, requester=requester)
    return StandardApiClient(config)

"""登记一台标准接口设备实例：设备资源、标准能力与接入信息一次登记齐。"""

from app.adapters.standard_api_config import (
    DEFAULT_TIMEOUT_SECONDS,
    STANDARD_ADAPTER_TYPE,
    StandardDeviceSpec,
    register_standard_device,
)
from app.adapters.standard_capabilities import (
    standard_capability_definitions,
    standard_capability_keys,
)
from app.devices.registry import register_capability, register_device
from app.domain.device import DeviceResource


def onboard_standard_device(
    *,
    device_id: str,
    vendor: str,
    category: str,
    device_type: str = "",
    name: str = "",
    location: str = "",
    auth_type: str = "bearer",
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    display_order: int | None = None,
    sim_mode: bool = True,
) -> None:
    """登记一台标准接口设备实例。

    设备资源、该厂商的一组标准能力、接入信息一次登记齐。接口地址属于设备实例配置
    （devices.items），由调用方按自己的来源写入。

    Args:
        device_id: 设备标识。
        vendor: 厂商标识，作为能力键前缀。
        category: 设备分类。
        device_type: 设备类型；为空时用分类。
        name: 显示名；为空时用设备标识。
        location: 位置。
        auth_type: 认证方式，bearer 或 api_key。
        timeout_seconds: 调设备接口的超时时间（秒）。
        display_order: 设备列表里的排序值。
        sim_mode: 是否模拟设备。
    """
    register_device(
        DeviceResource(
            device_id=device_id,
            name=name or device_id,
            category=category,
            device_type=device_type or category,
            location=location,
            sim_mode=sim_mode,
            adapter_type=STANDARD_ADAPTER_TYPE,
            capabilities=standard_capability_keys(vendor),
            display_order=display_order,
        )
    )
    for capability in standard_capability_definitions(vendor, category):
        register_capability(capability)
    register_standard_device(
        StandardDeviceSpec(
            device_id=device_id,
            vendor=vendor,
            category=category,
            auth_type=auth_type,
            timeout_seconds=timeout_seconds,
        )
    )

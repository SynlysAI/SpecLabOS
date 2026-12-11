"""设备网关配置与设备排序测试。"""

import pytest
from pydantic import ValidationError

from app.core.config import GatewaySettings, get_settings
from app.devices import load_builtin_devices
from app.devices.registry import register_device, unregister_device
from app.domain.device import DeviceResource
from app.services.device_service import DeviceService


def test_gateway_settings_have_safe_defaults() -> None:
    """没配网关时地址为空，发现功能关闭；令牌变量名与同步间隔有默认值。"""
    settings = GatewaySettings()

    assert settings.url == ""
    assert settings.token_env == "DEVICE_GATEWAY_TOKEN"
    assert settings.sync_interval_seconds == 60


def test_system_settings_expose_gateway_section() -> None:
    """系统配置里有 gateway 一节。"""
    assert isinstance(get_settings().gateway, GatewaySettings)


def test_gateway_sync_interval_must_be_positive() -> None:
    """同步间隔必须是正数。"""
    with pytest.raises(ValidationError):
        GatewaySettings(sync_interval_seconds=0)


def test_devices_sort_by_their_own_display_order_first() -> None:
    """带排序值的设备按它排；没有的才查内置顺序表，都不沾的排在最后。"""
    load_builtin_devices()
    middle = DeviceResource(
        device_id="gw_middle", name="网关设备", category="样例", display_order=3
    )
    unlisted = DeviceResource(device_id="gw_unlisted", name="未排序设备", category="样例")
    register_device(middle)
    register_device(unlisted)
    try:
        order = [device.device_id for device in DeviceService().list_devices()]
    finally:
        unregister_device("gw_middle")
        unregister_device("gw_unlisted")

    assert order.index("ir_2278") < order.index("gw_middle") < order.index("raman_2278")
    assert order.index("gw_unlisted") > order.index("micro_108")

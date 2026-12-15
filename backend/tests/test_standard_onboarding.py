"""登记标准设备实例的共用函数测试。"""

from app.adapters.standard_api_config import (
    STANDARD_ADAPTER_TYPE,
    get_standard_device_spec,
    unregister_standard_device,
)
from app.adapters.standard_capabilities import standard_capability_keys
from app.adapters.standard_onboarding import onboard_standard_device
from app.devices.registry import unregister_capability, unregister_device
from app.services.device_service import DeviceService

DEVICE_ID = "onboarding-test-device"
VENDOR = "obdemo"


def _cleanup() -> None:
    """清掉本测试登记的设备、能力与接入信息。"""
    unregister_device(DEVICE_ID)
    for key in standard_capability_keys(VENDOR):
        unregister_capability(key)
    unregister_standard_device(DEVICE_ID)


def test_onboarding_registers_device_capabilities_and_spec() -> None:
    """一次调用把设备资源、标准能力与接入信息登记齐。"""
    try:
        onboard_standard_device(
            device_id=DEVICE_ID,
            vendor=VENDOR,
            category="光谱仪",
            device_type="DemoSpectrometer",
            name="示例光谱仪",
            location="A-101",
            display_order=7,
            timeout_seconds=12.0,
        )

        device = DeviceService().get_device(DEVICE_ID)
        assert device is not None
        assert device.adapter_type == STANDARD_ADAPTER_TYPE
        assert device.device_type == "DemoSpectrometer"
        assert device.name == "示例光谱仪"
        assert device.location == "A-101"
        assert device.display_order == 7
        assert device.sim_mode is True
        keys = standard_capability_keys(VENDOR)
        assert device.capabilities == keys
        assert [item.capability_key for item in DeviceService().list_actions(DEVICE_ID)] == keys
        spec = get_standard_device_spec(DEVICE_ID)
        assert spec.vendor == VENDOR
        assert spec.category == "光谱仪"
        assert spec.auth_type == "bearer"
        assert spec.timeout_seconds == 12.0
    finally:
        _cleanup()


def test_onboarding_replaces_previous_registration() -> None:
    """同一台设备重复登记时以最后一次为准，不留旧记录。"""
    try:
        onboard_standard_device(device_id=DEVICE_ID, vendor=VENDOR, category="光谱仪", display_order=1)
        onboard_standard_device(
            device_id=DEVICE_ID, vendor=VENDOR, category="光谱仪", display_order=9, name="新名字"
        )

        device = DeviceService().get_device(DEVICE_ID)
        assert device.display_order == 9
        assert device.name == "新名字"
    finally:
        _cleanup()


def test_onboarding_defaults_name_to_device_id() -> None:
    """没给显示名时用设备标识，没给类型时用分类。"""
    try:
        onboard_standard_device(device_id=DEVICE_ID, vendor=VENDOR, category="光谱仪")

        device = DeviceService().get_device(DEVICE_ID)
        assert device.name == DEVICE_ID
        assert device.device_type == "光谱仪"
        assert device.display_order is None
    finally:
        _cleanup()

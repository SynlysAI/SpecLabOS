"""设备注册表测试。"""

from app.devices import load_builtin_devices
from app.devices.registry import (
    get_capability,
    get_device,
    get_local_executor,
    list_devices,
    register_capability,
    register_device,
    register_local_executor,
    unregister_capability,
    unregister_device,
)
from app.domain.capability import DeviceCapability
from app.domain.device import DeviceResource


def test_builtin_api_devices_have_migrated_to_gateway() -> None:
    """原内置 API 设备均已迁入设备网关，平台启动时不再写死注册它们。"""
    load_builtin_devices()

    for device_id in (
        "nmr_2278",
        "pi_2278",
        "gpc_2278",
        "ir_2278",
        "raman_2278",
        "lcms_2278",
        "resin_2278",
        "resin_2278_2",
        "resin_1438",
        "metal_108",
        "cat_108",
        "micro_108",
    ):
        assert get_device(device_id) is None


def test_dynamic_device_capability_and_executor_registration() -> None:
    """验证注册表支持动态登记与查询设备、能力声明及本地执行器。"""
    device_id = "reg-demo-01"
    cap_key = "reg_demo.ping"
    register_device(
        DeviceResource(
            device_id=device_id,
            name="注册表样例设备",
            category="注册表样例分类",
            device_type="DemoDevice",
        )
    )
    register_capability(
        DeviceCapability(
            capability_key=cap_key,
            device_category="注册表样例分类",
            name="探测",
            description="样例动作",
            step_mode="auto",
        )
    )
    register_local_executor(
        device_id,
        cap_key,
        lambda params, context: {
            "device": device_id,
            "action": "ping",
            "status": "completed",
            "response": params,
        },
    )
    try:
        device = get_device(device_id)
        capability = get_capability(cap_key)
        executor = get_local_executor(device_id, cap_key)

        assert device is not None
        assert device in list_devices()
        assert capability is not None and capability.name == "探测"
        assert executor is not None
        assert executor({"sample": "s-1"}, {"run_id": "run-1"}) == {
            "device": device_id,
            "action": "ping",
            "status": "completed",
            "response": {"sample": "s-1"},
        }
    finally:
        unregister_device(device_id)
        unregister_capability(cap_key)

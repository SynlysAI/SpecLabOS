"""设备路由测试。"""

import pytest
from fastapi.testclient import TestClient

from app.devices.registry import (
    register_capability,
    register_device,
    unregister_capability,
    unregister_device,
)
from app.domain.capability import DeviceCapability
from app.domain.device import DeviceResource
from main import app

TEST_DEVICE_ID = "route-demo-nmr"
TEST_CATEGORY = "路由测试核磁"


@pytest.fixture
def sample_device():
    """注册一台带可见动作和隐藏动作的临时设备，测完清理。"""
    register_device(
        DeviceResource(
            device_id=TEST_DEVICE_ID,
            name=TEST_DEVICE_ID,
            category=TEST_CATEGORY,
            device_type="NMRSpectrometer",
            location="A-203",
            display_order=0,
        )
    )
    visible_cap = DeviceCapability(
        capability_key="route_demo.upload_task_info",
        device_category=TEST_CATEGORY,
        name="下发检测参数",
        description="提交 task_info 参数列表",
        step_mode="confirm",
        parameter_schema={
            "type": "object",
            "properties": {
                "task_info": {"type": "array", "description": "任务参数列表"},
            },
            "required": ["task_info"],
        },
    )
    hidden_cap = DeviceCapability(
        capability_key="route_demo.health_check",
        device_category=TEST_CATEGORY,
        name="健康检查",
        description="仅内部探活用",
        step_mode="hidden",
    )
    register_capability(visible_cap)
    register_capability(hidden_cap)
    yield
    unregister_device(TEST_DEVICE_ID)
    unregister_capability(visible_cap.capability_key)
    unregister_capability(hidden_cap.capability_key)


def test_list_devices_returns_items_with_image_url(sample_device) -> None:
    """验证设备列表接口返回已注册设备并按 device_type 匹配设备图片。"""
    client = TestClient(app)

    response = client.get("/api/devices")

    assert response.status_code == 200
    data = response.json()
    assert "items" in data
    item = next(
        (entry for entry in data["items"] if entry["key"] == TEST_DEVICE_ID),
        None,
    )
    assert item is not None
    assert item["image_url"] == "/api/device-images/NMRSpectrometer"


def test_list_device_actions_returns_visible_items_and_filters_hidden(sample_device) -> None:
    """验证设备动作目录接口返回可见动作、转换参数类型并过滤隐藏动作。"""
    client = TestClient(app)

    response = client.get(f"/api/devices/{TEST_DEVICE_ID}/actions")

    assert response.status_code == 200
    data = response.json()
    assert [item["action_key"] for item in data["items"]] == [
        "route_demo.upload_task_info"
    ]
    assert any(
        field["name"] == "task_info" and field["type"] == "json"
        for field in data["items"][0]["parameter_schema"]
    )


def test_migrated_devices_are_no_longer_builtin() -> None:
    """验证原内置 API 设备均已迁到设备网关：没连网关时平台里查不到它们的动作。"""
    client = TestClient(app)

    for device_key in ("raman_2278", "nmr_2278", "pi_2278", "gpc_2278", "metal_108"):
        response = client.get(f"/api/devices/{device_key}/actions")
        assert response.status_code == 404

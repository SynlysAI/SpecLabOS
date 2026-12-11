"""设备能力目录测试。"""

import pytest
from fastapi.testclient import TestClient

from app.adapters.standard_api_client import StandardApiError
from app.adapters.standard_capabilities import (
    standard_capability_definitions,
    standard_capability_keys,
)
from app.devices import load_builtin_devices
from app.devices.registry import (
    register_capability,
    register_device,
    unregister_capability,
    unregister_device,
)
from app.domain.device import DeviceResource
from app.services.device_catalog_service import (
    build_device_catalog,
    clear_device_info_cache,
    is_stale_template,
)
from main import app

STD_DEVICE_ID = "std-catalog-device"
STD_CATEGORY = "标准测试设备"

INFO = {
    "device_id": "std-1",
    "capabilities": ["task.create", "task.stop", "task.start"],
    "task_types": [
        {
            "task_type": "acquire",
            "name": "采集",
            "params_schema": {
                "type": "object",
                "properties": {"sample_name": {"type": "string"}},
                "required": ["sample_name"],
            },
        },
        {"task_type": "clean", "name": "清洗"},
    ],
}


@pytest.fixture
def standard_device():
    """登记一台临时的标准接口设备，用完注销。"""
    load_builtin_devices()
    register_device(
        DeviceResource(
            device_id=STD_DEVICE_ID,
            name="标准设备",
            category=STD_CATEGORY,
            adapter_type="standard_api",
            capabilities=[],
        )
    )
    for capability in standard_capability_definitions("std", STD_CATEGORY):
        register_capability(capability)
    yield
    unregister_device(STD_DEVICE_ID)
    for key in standard_capability_keys("std"):
        unregister_capability(key)
    clear_device_info_cache()


def test_legacy_device_catalog_lists_visible_actions() -> None:
    """历史接口设备的目录来自代码注册的能力，不含隐藏动作。"""
    load_builtin_devices()

    catalog = build_device_catalog("nmr_2278")

    keys = [item["action_key"] for item in catalog["actions"]]
    assert catalog["standard"] is False
    assert catalog["task_types"] == []
    assert "nmr.start_task" in keys
    assert "nmr.health_check" not in keys
    start_task = next(item for item in catalog["actions"] if item["action_key"] == "nmr.start_task")
    assert start_task["parameter_schema"]["required"] == ["batch_id"]
    assert catalog["revision"].startswith("sha256:")


def test_standard_device_catalog_uses_device_info(standard_device) -> None:
    """标准接口设备的目录带上任务类型清单和支持的动作。"""

    def fetcher(device_id: str) -> dict:
        assert device_id == STD_DEVICE_ID
        return INFO

    catalog = build_device_catalog(STD_DEVICE_ID, info_fetcher=fetcher)

    assert catalog["standard"] is True
    assert catalog["info_available"] is True
    assert catalog["supported_actions"] == ["task.create", "task.stop", "task.start"]
    assert [item["task_type"] for item in catalog["task_types"]] == ["acquire", "clean"]
    assert catalog["task_types"][0]["params_schema"]["required"] == ["sample_name"]
    assert catalog["task_types"][1]["params_schema"] == {"type": "object"}
    assert "std.task_create" in [item["action_key"] for item in catalog["actions"]]


def test_standard_device_catalog_falls_back_when_info_unavailable(standard_device) -> None:
    """设备信息取不到时按 L0 处理并标出不可用。"""
    catalog = build_device_catalog(STD_DEVICE_ID, info_fetcher=lambda device_id: None)

    assert catalog["info_available"] is False
    assert catalog["task_types"] == []
    assert catalog["supported_actions"] == ["task.create", "task.stop"]


def test_revision_changes_only_with_schema_changes(standard_device) -> None:
    """参数定义或任务类型变了版本才变；改显示名不算。"""
    first = build_device_catalog(STD_DEVICE_ID, info_fetcher=lambda device_id: INFO)
    renamed = dict(INFO)
    renamed["task_types"] = [dict(INFO["task_types"][0], name="新名字"), INFO["task_types"][1]]
    second = build_device_catalog(STD_DEVICE_ID, info_fetcher=lambda device_id: renamed)
    changed = dict(INFO)
    changed["task_types"] = [
        {
            "task_type": "acquire",
            "name": "采集",
            "params_schema": {
                "type": "object",
                "properties": {"sample_name": {"type": "string"}, "scans": {"type": "integer"}},
                "required": ["sample_name"],
            },
        },
        INFO["task_types"][1],
    ]
    third = build_device_catalog(STD_DEVICE_ID, info_fetcher=lambda device_id: changed)

    assert first["revision"] == second["revision"]
    assert third["revision"] != first["revision"]


def test_is_stale_template_compares_revisions(standard_device) -> None:
    """模板记录的版本与设备当前版本不一致才算待复核。"""
    catalog = build_device_catalog(STD_DEVICE_ID, info_fetcher=lambda device_id: INFO)

    assert is_stale_template({"catalog_revision": catalog["revision"]}, catalog) is False
    assert is_stale_template({"catalog_revision": "sha256:old"}, catalog) is True
    assert is_stale_template({"catalog_revision": "sha256:old"}, None) is False
    assert is_stale_template({}, catalog) is False


def test_device_info_is_cached_and_survives_offline(standard_device, monkeypatch) -> None:
    """设备信息按缓存有效期复用；设备离线时沿用上一次成功的结果。"""
    calls = {"count": 0}

    class FakeInfoClient:
        def get_device_info(self) -> dict:
            calls["count"] += 1
            return INFO

    def broken_client(device_id: str):
        raise StandardApiError("设备连接失败")

    monkeypatch.setattr(
        "app.adapters.standard_api_config.build_standard_client",
        lambda device_id: FakeInfoClient(),
    )
    first = build_device_catalog(STD_DEVICE_ID)
    second = build_device_catalog(STD_DEVICE_ID)
    assert calls["count"] == 1
    assert first["revision"] == second["revision"]

    monkeypatch.setattr(
        "app.adapters.standard_api_config.build_standard_client",
        broken_client,
    )
    offline = build_device_catalog(STD_DEVICE_ID)
    assert offline["info_available"] is True
    assert offline["task_types"] == first["task_types"]


def test_catalog_route_returns_catalog() -> None:
    """目录接口返回带版本的设备能力目录。"""
    client = TestClient(app)

    response = client.get("/api/devices/nmr_2278/catalog")

    assert response.status_code == 200
    body = response.json()
    assert body["device_key"] == "nmr_2278"
    assert body["revision"].startswith("sha256:")
    assert "actions" in body and "task_types" in body


def test_catalog_route_rejects_unknown_device() -> None:
    """设备不存在时返回 404。"""
    client = TestClient(app)

    assert client.get("/api/devices/no-such-device/catalog").status_code == 404

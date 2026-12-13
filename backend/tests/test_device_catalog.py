"""设备能力目录测试。"""

from types import SimpleNamespace

import mongomock
import pytest
import requests
from fastapi.testclient import TestClient

import app.repositories.identity_repository as identity_repo
from app.adapters.standard_api_client import StandardApiClient, StandardApiConfig
from app.adapters.standard_capabilities import (
    standard_capability_definitions,
    standard_capability_keys,
)
from app.core.config import get_settings
from app.devices import load_builtin_devices
from app.devices.registry import (
    register_capability,
    register_device,
    unregister_capability,
    unregister_device,
)
from app.domain.capability import DeviceCapability
from app.domain.device import DeviceResource
from app.services import device_catalog_service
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


LEGACY_DEVICE_ID = "legacy-catalog-device"
LEGACY_CATEGORY = "历史测试设备"


@pytest.fixture
def legacy_device():
    """登记一台临时历史接口设备（含一个可见动作与一个隐藏动作），用完注销。"""
    register_device(
        DeviceResource(
            device_id=LEGACY_DEVICE_ID,
            name="历史设备",
            category=LEGACY_CATEGORY,
            adapter_type="local",
        )
    )
    visible = DeviceCapability(
        capability_key="legacy_demo.start_task",
        device_category=LEGACY_CATEGORY,
        name="开始任务",
        description="启动任务",
        step_mode="auto",
        parameter_schema={
            "type": "object",
            "properties": {"batch_id": {"type": "number"}},
            "required": ["batch_id"],
        },
    )
    hidden = DeviceCapability(
        capability_key="legacy_demo.health_check",
        device_category=LEGACY_CATEGORY,
        name="健康检查",
        description="隐藏探活",
        step_mode="hidden",
    )
    register_capability(visible)
    register_capability(hidden)
    yield
    unregister_device(LEGACY_DEVICE_ID)
    unregister_capability(visible.capability_key)
    unregister_capability(hidden.capability_key)


def test_legacy_device_catalog_lists_visible_actions(legacy_device) -> None:
    """历史接口设备的目录来自代码注册的能力，不含隐藏动作。"""
    catalog = build_device_catalog(LEGACY_DEVICE_ID)

    keys = [item["action_key"] for item in catalog["actions"]]
    assert catalog["standard"] is False
    assert catalog["task_types"] == []
    assert "legacy_demo.start_task" in keys
    assert "legacy_demo.health_check" not in keys
    start_task = next(
        item for item in catalog["actions"] if item["action_key"] == "legacy_demo.start_task"
    )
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


def _info_client(requester) -> StandardApiClient:
    """构造读设备信息用的客户端，实例超时按默认的 30 秒。"""
    return StandardApiClient(
        StandardApiConfig(base_url="http://std.local", timeout_seconds=30.0),
        requester=requester,
    )


def _info_response(**kwargs) -> SimpleNamespace:
    """返回包着设备信息的 200 响应。"""
    return SimpleNamespace(
        status_code=200,
        json=lambda: {"code": 0, "message": "ok", "data": INFO},
    )


def test_device_info_is_cached_and_survives_offline(standard_device, monkeypatch) -> None:
    """设备信息按缓存有效期复用；设备离线时沿用上一次成功的结果。"""
    calls = {"count": 0}

    def info_requester(**kwargs) -> SimpleNamespace:
        calls["count"] += 1
        return _info_response()

    def offline_requester(**kwargs) -> dict:
        raise requests.exceptions.ConnectionError("设备连接失败")

    monkeypatch.setattr(
        "app.adapters.standard_api_config.build_standard_client",
        lambda device_id: _info_client(info_requester),
    )
    first = build_device_catalog(STD_DEVICE_ID)
    second = build_device_catalog(STD_DEVICE_ID)
    assert calls["count"] == 1
    assert first["revision"] == second["revision"]

    # 只让正向缓存过期，保留上一次成功的结果，模拟设备在缓存有效期内掉线
    device_catalog_service._INFO_CACHE.clear()
    monkeypatch.setattr(
        "app.adapters.standard_api_config.build_standard_client",
        lambda device_id: _info_client(offline_requester),
    )
    offline = build_device_catalog(STD_DEVICE_ID)
    assert offline["info_available"] is True
    assert offline["task_types"] == first["task_types"]


def test_device_info_failure_is_cached_with_short_timeout(standard_device, monkeypatch) -> None:
    """读设备信息用短超时；失败后一段时间内不再重连，按取不到处理。"""
    calls: list[dict] = []

    def offline_requester(**kwargs) -> dict:
        calls.append(kwargs)
        raise requests.exceptions.ConnectionError("设备离线")

    monkeypatch.setattr(
        "app.adapters.standard_api_config.build_standard_client",
        lambda device_id: _info_client(offline_requester),
    )

    first = build_device_catalog(STD_DEVICE_ID)
    second = build_device_catalog(STD_DEVICE_ID)

    assert len(calls) == 1
    # 目录会被模板列表、画布、校验、下发反复用到，不能按实例的 30 秒超时去等一台离线设备
    assert calls[0]["timeout"] <= 5
    assert first["info_available"] is False
    assert second["info_available"] is False

    # 失败缓存过期后会再试一次
    device_catalog_service._INFO_CACHE[STD_DEVICE_ID] = (0.0, None)
    build_device_catalog(STD_DEVICE_ID)
    assert len(calls) == 2


def test_is_stale_template_ignores_unavailable_info(standard_device) -> None:
    """设备信息取不到时无从比较版本，不标待复核。"""
    catalog = build_device_catalog(STD_DEVICE_ID, info_fetcher=lambda device_id: None)

    assert is_stale_template({"catalog_revision": "sha256:old"}, catalog) is False


def test_catalog_route_requires_login(monkeypatch) -> None:
    """目录接口要求登录，匿名请求不能触发对设备的连接。"""
    monkeypatch.setattr(get_settings().auth, "enabled", True)
    monkeypatch.setattr(identity_repo, "_USER_CLIENT", mongomock.MongoClient())
    client = TestClient(app)

    response = client.get("/api/devices/nmr_2278/catalog")

    assert response.status_code == 401


def test_catalog_route_returns_catalog(legacy_device) -> None:
    """目录接口返回带版本的设备能力目录。"""
    client = TestClient(app)

    response = client.get(f"/api/devices/{LEGACY_DEVICE_ID}/catalog")

    assert response.status_code == 200
    body = response.json()
    assert body["device_key"] == LEGACY_DEVICE_ID
    assert body["revision"].startswith("sha256:")
    assert "actions" in body and "task_types" in body


def test_catalog_route_rejects_unknown_device() -> None:
    """设备不存在时返回 404。"""
    client = TestClient(app)

    assert client.get("/api/devices/no-such-device/catalog").status_code == 404

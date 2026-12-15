"""SmartAccess 路由测试。"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import quote

import mongomock
import pytest
from fastapi.testclient import TestClient

from app.api.routes import smartaccess
from app.core import auth as auth_module
from app.core.config import get_settings
from app.repositories.data_asset_repository import DataAssetRepository
from app.repositories.device_permission_repository import (
    DevicePermissionRepository,
)
from app.repositories.identity_repository import UserRepository
from app.repositories.smartaccess_device_repository import SmartAccessDeviceRepository
from app.repositories.smartaccess_repository import SmartAccessRepository
from app.schemas.smartaccess import SmartAccessTemplatePublishRequest
from app.services.device_permission_service import DevicePermissionService
from app.services.smartaccess_service import SmartAccessService
from main import app


_TEST_SECRET = "dev-secret-ai4ms-2026"


def _workflow_payload() -> dict:
    """构造 SmartAccess workflow 快照。

    Returns:
        workflow 字典。
    """
    return {
        "metadata": {
            "workflow_id": "wf_weixin",
            "template_id": "tpl_weixin",
            "template_version": "1.0.0",
            "anchor_profile": "weixin",
        },
        "steps": [{"id": "open", "anchor_id": "open", "action": "click"}],
    }


def _install_auth_user(monkeypatch, user_id: str, username: str) -> dict:
    """为 SmartAccess 路由测试安装隔离用户和权限服务。

    Args:
        monkeypatch: pytest monkeypatch 夹具。
        user_id: 测试用户 ID。
        username: 测试用户名。

    Returns:
        包含请求头和权限服务的测试上下文。
    """
    import app.repositories.identity_repository as identity_repo

    monkeypatch.setattr(get_settings().auth, "enabled", True)
    monkeypatch.setattr(get_settings().auth, "secret", _TEST_SECRET)
    monkeypatch.setattr(identity_repo, "_USER_CLIENT", mongomock.MongoClient())
    UserRepository.get_collection().insert_one(
        {
            "user_id": user_id,
            "username": username,
            "role": "user",
            "status": "active",
            "organization": "",
            "password_hash": "x",
        }
    )
    permission_repository = DevicePermissionRepository(
        mongomock.MongoClient()["smartaccess_permission_test"]
    )
    permission_service = DevicePermissionService(permission_repository)
    monkeypatch.setattr(
        smartaccess,
        "get_device_permission_service",
        lambda: permission_service,
    )
    token = auth_module.generate_access_token(user_id, username, "user")
    return {
        "headers": {"Authorization": f"Bearer {token}"},
        "permission_service": permission_service,
    }


def test_create_smartaccess_run_requires_device_control_permission(
    fake_smartaccess_service,
    monkeypatch,
) -> None:
    """验证用户 Token 下发 SmartAccess 运行需具备对应虚拟设备控制权限。"""
    user_id = "u_xiaoxu"
    username = "xiaoxu"
    context = _install_auth_user(monkeypatch, user_id, username)
    headers = context["headers"]
    permission_service = context["permission_service"]
    fake_smartaccess_service.publish_template(
        SmartAccessTemplatePublishRequest(
            template_id="tpl_vpn_test",
            template_version="1.0.0",
            workflow_id="wf_vpn",
            name="vpn导入弹窗测试",
            anchor_profile="vpn导入弹窗测试",
            source_device_id="vpn导入弹窗测试",
            published_by="smartaccess",
            workflow=_workflow_payload(),
        )
    )
    client = TestClient(app)

    payload = {
        "template_id": "tpl_vpn_test",
        "template_version": "1.0.0",
        "smartaccess_node_id": "vpn导入弹窗测试",
        "target_device_id": "vpn导入弹窗测试",
        "requested_by": username,
    }

    rejected_response = client.post(
        "/api/smartaccess/runs",
        headers=headers,
        json=payload,
    )
    permission_service.grant(
        user_id,
        "smartaccess:vpn导入弹窗测试",
        "admin",
    )
    accepted_response = client.post(
        "/api/smartaccess/runs",
        headers=headers,
        json=payload,
    )

    assert rejected_response.status_code == 403
    assert accepted_response.status_code == 200


def test_publish_smartaccess_template_grants_first_publisher_control(
    fake_smartaccess_service,
    monkeypatch,
) -> None:
    """验证普通用户首次发布 SmartAccess 虚拟设备时自动获得控制权限。"""
    user_id = "u_first_publisher"
    username = "first_publisher"
    context = _install_auth_user(monkeypatch, user_id, username)
    headers = context["headers"]
    permission_service = context["permission_service"]
    client = TestClient(app)

    response = client.post(
        "/api/smartaccess/templates/publish",
        headers=headers,
        json={
            "template_id": "tpl_first_device",
            "template_version": "1.0.0",
            "workflow_id": "wf_first_device",
            "name": "首次发布设备流程",
            "anchor_profile": "首次发布设备",
            "source_device_id": "首次发布设备",
            "published_by": username,
            "workflow": _workflow_payload(),
        },
    )

    assert response.status_code == 200
    assert permission_service.list_grants_by_device(
        "smartaccess:首次发布设备"
    )[0]["user_id"] == user_id


def test_publish_smartaccess_template_does_not_grant_when_device_has_grants(
    fake_smartaccess_service,
    monkeypatch,
) -> None:
    """验证已有授权关系的 SmartAccess 设备不会因普通用户发布而静默扩权。"""
    user_id = "u_second_publisher"
    username = "second_publisher"
    context = _install_auth_user(monkeypatch, user_id, username)
    headers = context["headers"]
    permission_service = context["permission_service"]
    permission_service.grant(
        "u_existing_owner",
        "smartaccess:已有授权设备",
        "admin",
    )
    client = TestClient(app)

    response = client.post(
        "/api/smartaccess/templates/publish",
        headers=headers,
        json={
            "template_id": "tpl_existing_device",
            "template_version": "1.0.0",
            "workflow_id": "wf_existing_device",
            "name": "已有授权设备流程",
            "anchor_profile": "已有授权设备",
            "source_device_id": "已有授权设备",
            "published_by": username,
            "workflow": _workflow_payload(),
        },
    )
    grants = permission_service.list_grants_by_device(
        "smartaccess:已有授权设备"
    )

    assert response.status_code == 200
    assert {item["user_id"] for item in grants} == {"u_existing_owner"}


def test_publish_and_list_smartaccess_template(fake_smartaccess_service) -> None:
    """验证 SmartAccess 模板发布和列表接口。"""
    client = TestClient(app)

    response = client.post(
        "/api/smartaccess/templates/publish",
        json={
            "template_id": "tpl_weixin",
            "template_version": "1.0.0",
            "workflow_id": "wf_weixin",
            "name": "微信流程",
            "anchor_profile": "weixin",
            "source_device_id": "weixin",
            "published_by": "smartaccess",
            "workflow": _workflow_payload(),
        },
    )

    assert response.status_code == 200
    assert response.json()["template_id"] == "tpl_weixin"

    list_response = client.get("/api/smartaccess/templates")
    assert list_response.status_code == 200
    assert any(
        item["template_id"] == "tpl_weixin"
        for item in list_response.json()["items"]
    )


def test_list_smartaccess_template_filters_source_device_id(
    fake_smartaccess_service,
) -> None:
    """验证 SmartAccess 模板列表可按发布执行端过滤。"""

    client = TestClient(app)
    for source_device_id in ("pc-xiaoxu", "pc-other"):
        response = client.post(
            "/api/smartaccess/templates/publish",
            json={
                "template_id": f"tpl_{source_device_id}",
                "template_version": "1.0.0",
                "workflow_id": f"wf_{source_device_id}",
                "name": f"{source_device_id} 流程",
                "anchor_profile": "weixin",
                "source_device_id": source_device_id,
                "published_by": "smartaccess",
                "workflow": _workflow_payload(),
            },
        )
        assert response.status_code == 200

    list_response = client.get(
        "/api/smartaccess/templates?source_device_id=pc-xiaoxu"
    )

    assert list_response.status_code == 200
    items = list_response.json()["items"]
    assert [item["source_device_id"] for item in items] == ["pc-xiaoxu"]


def test_register_smartaccess_node_detects_fingerprint_conflict(
    fake_smartaccess_node_service,
) -> None:
    """验证相同节点 ID 绑定不同机器指纹时返回冲突。"""

    client = TestClient(app)
    first_response = client.post(
        "/api/smartaccess/nodes/register",
        json={
            "node_id": "pc-xiaoxu",
            "machine_fingerprint": "fingerprint-a",
            "device_info": {"hostname": "host-a"},
        },
    )
    same_response = client.post(
        "/api/smartaccess/nodes/register",
        json={
            "node_id": "pc-xiaoxu",
            "machine_fingerprint": "fingerprint-a",
            "device_info": {"hostname": "host-a"},
        },
    )
    conflict_response = client.post(
        "/api/smartaccess/nodes/register",
        json={
            "node_id": "pc-xiaoxu",
            "machine_fingerprint": "fingerprint-b",
            "device_info": {"hostname": "host-b"},
        },
    )

    assert first_response.status_code == 200
    assert same_response.status_code == 200
    assert conflict_response.status_code == 409
    assert conflict_response.json()["detail"]["conflict"] is True


def test_smartaccess_routes_require_bearer_token_when_configured(
    fake_smartaccess_service,
    monkeypatch,
) -> None:
    """验证配置 SmartAccess API Token 后路由需要 Bearer Token。"""
    monkeypatch.setattr(
        smartaccess,
        "get_settings",
        lambda: SimpleNamespace(
            smartaccess=SimpleNamespace(api_token="dev-smartaccess-token"),
            external_api=SimpleNamespace(api_token=""),
        ),
        raising=False,
    )
    client = TestClient(app)

    rejected_response = client.get("/api/smartaccess/templates")
    accepted_response = client.get(
        "/api/smartaccess/templates",
        headers={"Authorization": "Bearer dev-smartaccess-token"},
    )

    assert rejected_response.status_code == 401
    assert accepted_response.status_code == 200


def test_smartaccess_routes_allow_dev_mode_when_auth_disabled(
    fake_smartaccess_service,
    monkeypatch,
) -> None:
    """验证显式关闭鉴权时即使配置令牌也保持本地免认证。"""
    monkeypatch.setattr(
        smartaccess,
        "get_settings",
        lambda: SimpleNamespace(
            smartaccess=SimpleNamespace(api_token="configured-token"),
            external_api=SimpleNamespace(api_token="external-token"),
            auth=SimpleNamespace(enabled=False),
        ),
        raising=False,
    )
    client = TestClient(app)

    response = client.get("/api/smartaccess/templates")

    assert response.status_code == 200


def test_create_smartaccess_run_and_append_event(fake_smartaccess_service) -> None:
    """验证 SmartAccess 运行创建和状态事件回传。"""
    client = TestClient(app)
    client.post(
        "/api/smartaccess/templates/publish",
        json={
            "template_id": "tpl_weixin_run",
            "template_version": "1.0.0",
            "workflow_id": "wf_weixin",
            "name": "微信流程",
            "anchor_profile": "weixin",
            "source_device_id": "weixin",
            "published_by": "smartaccess",
            "workflow": _workflow_payload(),
        },
    )

    run_response = client.post(
        "/api/smartaccess/runs",
        json={
            "template_id": "tpl_weixin_run",
            "template_version": "1.0.0",
            "smartaccess_node_id": "weixin",
            "target_device_id": "weixin",
            "requested_by": "admin",
        },
    )

    assert run_response.status_code == 200
    run_id = run_response.json()["run_id"]

    event_response = client.post(
        f"/api/smartaccess/runs/{run_id}/events",
        json={
            "event_id": f"evt-route-{run_id}",
            "event_type": "run.started",
            "status": "running",
            "payload": {},
        },
    )

    assert event_response.status_code == 200

    list_response = client.get("/api/smartaccess/runs")
    assert list_response.status_code == 200
    assert any(item["run_id"] == run_id for item in list_response.json()["items"])

    detail_response = client.get(f"/api/smartaccess/runs/{run_id}")
    assert detail_response.json()["status"] == "running"


def test_append_smartaccess_event_rejects_missing_run(fake_smartaccess_service) -> None:
    """验证不存在的 SmartAccess 运行事件回传返回 404。"""
    client = TestClient(app)

    response = client.post(
        "/api/smartaccess/runs/missing-run/events",
        json={
            "event_id": "evt-route-missing-run",
            "event_type": "run.started",
            "status": "running",
            "payload": {},
        },
    )

    assert response.status_code == 404


def test_unified_workflow_runs_include_smartaccess_source(
    fake_smartaccess_service,
) -> None:
    """验证统一任务列表包含 SmartAccess 来源。"""
    client = TestClient(app)
    client.post(
        "/api/smartaccess/templates/publish",
        json={
            "template_id": "tpl_weixin_list",
            "template_version": "1.0.0",
            "workflow_id": "wf_weixin",
            "name": "微信流程",
            "anchor_profile": "weixin",
            "source_device_id": "weixin",
            "published_by": "smartaccess",
            "workflow": _workflow_payload(),
        },
    )
    client.post(
        "/api/smartaccess/runs",
        json={
            "template_id": "tpl_weixin_list",
            "template_version": "1.0.0",
            "smartaccess_node_id": "weixin",
            "target_device_id": "weixin",
            "requested_by": "admin",
        },
    )

    response = client.get("/api/workflow-runs")

    assert response.status_code == 200
    data = response.json()
    assert "items" in data
    assert all("source" in item for item in data["items"])
    assert any(item["source"] == "smartaccess" for item in data["items"])


@pytest.fixture(autouse=True)
def _isolated_image_service(fake_smartaccess_image_service):
    """本模块的设备同步与图片接口统一使用隔离的图片服务（内存 Mongo + 内存 MinIO）。"""


def test_upload_device_image_route_stores_image(fake_minio) -> None:
    """验证设备图片上传接口写入对象存储并返回访问地址，图片可经静态地址读回。"""
    client = TestClient(app)

    response = client.post(
        "/api/smartaccess/device-images",
        data={"source_device_id": "pc-workstation"},
        files={"file": ("device.png", b"fake-png-content", "image/png")},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["source_device_id"] == "pc-workstation"
    assert data["image_url"].startswith("/api/device-images/smartaccess-device-")
    assert "?v=" in data["image_url"]
    stored = list(fake_minio.objects.values())
    assert stored == [(b"fake-png-content", "image/png")]

    image = client.get(data["image_url"])
    assert image.status_code == 200
    assert image.content == b"fake-png-content"
    assert image.headers["content-type"].startswith("image/png")
    assert image.headers["cache-control"] == "public, max-age=31536000, immutable"


def test_upload_view_image_route_stores_image_and_detail_exposes_it(
    fake_database,
    monkeypatch,
) -> None:
    """验证视图截图上传后写入对象存储，并在设备详情里按视图给出访问地址。"""
    monkeypatch.setattr(smartaccess, "get_database", lambda: fake_database)
    client = TestClient(app)
    client.post(
        "/api/smartaccess/devices/sync",
        json={
            "device_id": "dev-1",
            "node_id": "pc-workstation",
            "name": "设备一",
            "anchors_revision": "sha256:a",
            "anchors": {
                "profile_id": "dev-1",
                "views": [{"view_id": "main", "anchors": [{"id": "开始按钮"}]}],
            },
        },
    )

    response = client.post(
        "/api/smartaccess/devices/dev-1/view-images",
        data={"view_id": "main", "anchors_revision": "sha256:a"},
        files={"file": ("capture.png", b"capture-bytes", "image/png")},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["device_id"] == "dev-1"
    assert data["view_id"] == "main"
    assert data["anchors_revision"] == "sha256:a"
    assert data["image_url"].startswith("/api/device-images/smartaccess-view-")
    assert client.get(data["image_url"]).content == b"capture-bytes"

    detail = client.get("/api/smartaccess/devices/dev-1").json()
    assert detail["view_images"] == {"main": data["image_url"]}
    assert detail["image_url"] == ""

    # 再次同步时视图已被删除，对应截图随之清理
    client.post(
        "/api/smartaccess/devices/sync",
        json={
            "device_id": "dev-1",
            "node_id": "pc-workstation",
            "name": "设备一",
            "anchors_revision": "sha256:b",
            "anchors": {"profile_id": "dev-1", "views": []},
        },
    )
    assert client.get("/api/smartaccess/devices/dev-1").json()["view_images"] == {}
    assert client.get(data["image_url"]).status_code == 404


def test_device_image_route_keeps_serving_builtin_device_type_images(
    tmp_path,
    monkeypatch,
) -> None:
    """验证内置设备类型图仍从本地图片目录读取，不受对象存储改动影响。"""
    monkeypatch.setattr(get_settings().device_images, "image_dir", str(tmp_path))
    (tmp_path / "NMRSpectrometer.png").write_bytes(b"builtin")
    client = TestClient(app)

    response = client.get("/api/device-images/NMRSpectrometer")

    assert response.status_code == 200
    assert response.content == b"builtin"


def test_sync_device_stores_anchors_and_legacy_sync_keeps_them(
    fake_database,
    monkeypatch,
) -> None:
    """带锚点的同步写入锚点；旧版站端不带锚点的同步不覆盖；中文设备 ID 可读。"""
    monkeypatch.setattr(smartaccess, "get_database", lambda: fake_database)
    client = TestClient(app)
    device_id = "氟基-2236实验室-元能极片电阻仪-01"
    anchors = {
        "profile_id": device_id,
        "views": [{"view_id": "main", "anchors": [{"id": "开始按钮"}]}],
    }

    first = client.post(
        "/api/smartaccess/devices/sync",
        json={
            "device_id": device_id,
            "node_id": "pc-workstation",
            "name": "电阻仪",
            "window_title": "电阻仪",
            "published_by": "xiaoxu",
            "anchors_revision": "sha256:abc",
            "anchors": anchors,
        },
    )
    assert first.status_code == 200
    assert first.json()["anchors_revision"] == "sha256:abc"
    assert first.json()["anchors"] == anchors
    assert first.json()["anchors_updated_at"]

    legacy = client.post(
        "/api/smartaccess/devices/sync",
        json={"device_id": device_id, "node_id": "pc-workstation"},
    )
    assert legacy.status_code == 200
    assert "anchors" not in legacy.json()

    detail = client.get(f"/api/smartaccess/devices/{device_id}")
    assert detail.status_code == 200
    assert detail.json()["anchors"] == anchors
    assert detail.json()["anchors_revision"] == "sha256:abc"
    assert detail.json()["anchors_updated_at"]

    listing = client.get("/api/smartaccess/devices")
    assert listing.status_code == 200
    assert [item["device_id"] for item in listing.json()["items"]] == [device_id]

    missing = client.get("/api/smartaccess/devices/不存在的设备")
    assert missing.status_code == 404


class _RecordingPublisher:
    """记录下发消息的测试发布器。"""

    def __init__(self) -> None:
        """初始化消息列表。"""
        self.messages = []

    def publish_run_requested(self, payload: dict) -> None:
        """记录运行请求消息。

        Args:
            payload: 运行请求消息。
        """
        self.messages.append(payload)


def _canvas_graph() -> dict:
    """构造一条含一个单击节点的画布。"""
    return {
        "format": "sa-canvas/v1",
        "device_id": "dev-1",
        "nodes": [
            {"id": "n1", "type": "start", "position": {"x": 0, "y": 0}},
            {
                "id": "n2",
                "type": "click",
                "position": {"x": 300, "y": 0},
                "data": {
                    "viewId": "main",
                    "anchorId": "开始按钮",
                    "waitSeconds": 1,
                    "requiresConfirmation": False,
                },
            },
            {"id": "n3", "type": "end", "position": {"x": 600, "y": 0}},
        ],
        "edges": [
            {"id": "e1", "source": "n1", "target": "n2"},
            {"id": "e2", "source": "n2", "target": "n3"},
        ],
    }


def _sync_device(client: TestClient, anchors_revision: str = "sha256:a") -> None:
    """同步一台带锚点配置的设备。"""
    response = client.post(
        "/api/smartaccess/devices/sync",
        json={
            "device_id": "dev-1",
            "node_id": "pc-workstation",
            "name": "设备一",
            "anchors_revision": anchors_revision,
            "anchors": {
                "profile_id": "dev-1",
                "views": [{"view_id": "main", "anchors": [{"id": "开始按钮"}]}],
            },
        },
    )
    assert response.status_code == 200, response.text


def _install_canvas_and_template_services(
    fake_database,
    monkeypatch,
) -> _RecordingPublisher:
    """让画布与模板接口都使用测试数据库。

    Args:
        fake_database: mongomock 测试数据库。
        monkeypatch: pytest monkeypatch 夹具。

    Returns:
        记录下发消息的发布器。
    """
    from app.api.routes import smartaccess_canvas
    from app.services.smartaccess_canvas_service import SmartAccessCanvasService

    canvas_service = SmartAccessCanvasService(
        template_repository=SmartAccessRepository(fake_database),
        device_repository=SmartAccessDeviceRepository(fake_database),
    )
    monkeypatch.setattr(
        smartaccess_canvas,
        "get_smartaccess_canvas_service",
        lambda: canvas_service,
    )
    publisher = _RecordingPublisher()
    template_service = SmartAccessService(
        repository=SmartAccessRepository(fake_database),
        publisher=publisher,
        data_repository=DataAssetRepository(fake_database),
        device_repository=SmartAccessDeviceRepository(fake_database),
    )
    monkeypatch.setattr(smartaccess, "get_smartaccess_service", lambda: template_service)
    monkeypatch.setattr(smartaccess, "get_database", lambda: fake_database)
    return publisher


def test_canvas_validate_reports_anchor_issues(fake_database, monkeypatch) -> None:
    """校验接口按设备锚点报告问题，且不落库。"""
    _install_canvas_and_template_services(fake_database, monkeypatch)
    client = TestClient(app)
    _sync_device(client)

    ok = client.post(
        "/api/smartaccess/canvas/validate",
        json={"device_id": "dev-1", "graph": _canvas_graph()},
    )
    assert ok.status_code == 200
    assert ok.json()["ok"] is True

    broken = _canvas_graph()
    broken["nodes"][1]["data"]["anchorId"] = "不存在的锚点"
    bad = client.post(
        "/api/smartaccess/canvas/validate",
        json={"device_id": "dev-1", "graph": broken},
    )
    assert bad.status_code == 200
    assert bad.json()["ok"] is False
    assert bad.json()["issues"][0]["node_id"] == "n2"
    assert bad.json()["issues"][0]["field"] == "anchorId"
    assert client.get("/api/smartaccess/templates").json()["items"] == []


def test_canvas_save_creates_web_template_and_dispatch_uses_it(
    fake_database,
    monkeypatch,
) -> None:
    """保存云端模板后来源为 web 并带布局；版本冲突返回 409；下发沿用 create_run。"""
    publisher = _install_canvas_and_template_services(fake_database, monkeypatch)
    client = TestClient(app)
    _sync_device(client)
    save_payload = {
        "template_id": "wf_画布测试",
        "template_version": "1.0.0",
        "device_id": "dev-1",
        "name": "画布测试",
        "remark": "首版",
        "graph": _canvas_graph(),
    }

    saved = client.post("/api/smartaccess/canvas/save", json=save_payload)
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["source"] == "web"
    assert body["remark"] == "首版"
    assert body["stale"] is False
    assert body["source_device_id"] == "pc-workstation"
    assert body["anchor_profile"] == "dev-1"
    assert body["layout"]["format"] == "sa-canvas/v1"
    assert body["workflow"]["steps"] == [
        {
            "id": "step_1",
            "action": "click",
            "anchor_id": "开始按钮",
            "view_id": "main",
            "requires_confirmation": False,
            "wait_seconds": 1.0,
        }
    ]

    conflict = client.post("/api/smartaccess/canvas/save", json=save_payload)
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["next_version"] == "1.0.1"

    listed = client.get(
        "/api/smartaccess/templates", params={"source": "web"}
    ).json()["items"]
    assert [item["template_id"] for item in listed] == ["wf_画布测试"]
    assert listed[0]["source"] == "web"
    assert "layout" not in listed[0]

    detail = client.get(
        f"/api/smartaccess/templates/{quote('wf_画布测试')}/versions/1.0.0",
        params={"source_device_id": "pc-workstation"},
    ).json()
    assert detail["layout"]["nodes"][1]["type"] == "click"

    created = client.post(
        "/api/smartaccess/runs",
        json={
            "template_id": "wf_画布测试",
            "template_version": "1.0.0",
            "smartaccess_node_id": "pc-workstation",
            "target_device_id": "dev-1",
            "requested_by": "web",
        },
    )
    assert created.status_code == 200, created.text
    message = publisher.messages[-1]
    assert message["type"] == "run.requested"
    assert message["workflow"] == body["workflow"]
    expires_at = datetime.fromisoformat(message["expires_at"])
    assert expires_at.tzinfo is not None
    assert (
        timedelta(0)
        < expires_at - datetime.now(timezone.utc)
        <= timedelta(seconds=1805)
    )
    assert client.get("/api/smartaccess/runs").json()["items"][0][
        "template_source"
    ] == "web"


def test_canvas_save_overwrite_replaces_web_template(
    fake_database,
    monkeypatch,
) -> None:
    """带 overwrite 保存云端模板时原地覆盖：仍只有一条，内容更新且首次发布时间保留。"""
    _install_canvas_and_template_services(fake_database, monkeypatch)
    client = TestClient(app)
    _sync_device(client)
    save_payload = {
        "template_id": "wf_画布测试",
        "template_version": "1.0.0",
        "device_id": "dev-1",
        "name": "画布测试",
        "remark": "首版",
        "graph": _canvas_graph(),
    }
    first = client.post("/api/smartaccess/canvas/save", json=save_payload)
    assert first.status_code == 200, first.text

    overwritten = client.post(
        "/api/smartaccess/canvas/save",
        json={**save_payload, "remark": "改版", "overwrite": True},
    )

    assert overwritten.status_code == 200, overwritten.text
    assert overwritten.json()["remark"] == "改版"
    assert overwritten.json()["published_at"] == first.json()["published_at"]
    listed = client.get(
        "/api/smartaccess/templates", params={"source": "web"}
    ).json()["items"]
    assert [item["template_id"] for item in listed] == ["wf_画布测试"]


def test_canvas_save_overwrite_refuses_station_published_template(
    fake_database,
    monkeypatch,
) -> None:
    """站端发布的模板不能被云端保存覆盖，带 overwrite 也返回 409。"""
    _install_canvas_and_template_services(fake_database, monkeypatch)
    client = TestClient(app)
    _sync_device(client)
    published = client.post(
        "/api/smartaccess/templates/publish",
        json={
            "template_id": "wf_站端",
            "template_version": "1.0.0",
            "source_device_id": "pc-workstation",
            "name": "站端流程",
            "workflow": {"metadata": {"workflow_id": "wf_站端"}, "steps": []},
        },
    )
    assert published.status_code == 200, published.text

    conflict = client.post(
        "/api/smartaccess/canvas/save",
        json={
            "template_id": "wf_站端",
            "template_version": "1.0.0",
            "device_id": "dev-1",
            "name": "云端改版",
            "overwrite": True,
            "graph": _canvas_graph(),
        },
    )

    assert conflict.status_code == 409
    assert "站端发布" in conflict.json()["detail"]["message"]


def test_canvas_template_marked_stale_after_device_republish(
    fake_database,
    monkeypatch,
) -> None:
    """设备锚点版本变化后，引用旧版本的云端模板标为待复核。"""
    _install_canvas_and_template_services(fake_database, monkeypatch)
    client = TestClient(app)
    _sync_device(client)
    client.post(
        "/api/smartaccess/canvas/save",
        json={
            "template_id": "wf_待复核",
            "template_version": "1.0.0",
            "device_id": "dev-1",
            "graph": _canvas_graph(),
        },
    )

    _sync_device(client, anchors_revision="sha256:b")
    items = client.get("/api/smartaccess/templates").json()["items"]
    assert items[0]["stale"] is True


@pytest.mark.parametrize(
    ("template_id", "template_version"),
    [
        ("../evil", "1.0.0"),
        ("a/b", "1.0.0"),
        ("a\\b", "1.0.0"),
        ("wf", "1 0"),
        ("w", "1.0.0"),
        ("ab\n", "1.0.0"),
        ("ok", ".."),
        ("ok", "."),
        ("ok.", "1.0.0"),
        ("new", "1.0.0"),
    ],
)
def test_canvas_save_rejects_unsafe_identifiers(
    fake_database,
    fake_smartaccess_service,
    monkeypatch,
    template_id: str,
    template_version: str,
) -> None:
    """模板 ID 或版本不合法时返回 400，且不落库。"""
    from app.api.routes import smartaccess_canvas
    from app.services.smartaccess_canvas_service import SmartAccessCanvasService

    canvas_service = SmartAccessCanvasService(
        template_repository=SmartAccessRepository(fake_database),
        device_repository=SmartAccessDeviceRepository(fake_database),
    )
    monkeypatch.setattr(
        smartaccess_canvas, "get_smartaccess_canvas_service", lambda: canvas_service
    )
    monkeypatch.setattr(smartaccess, "get_database", lambda: fake_database)
    client = TestClient(app)
    _sync_device(client)

    response = client.post(
        "/api/smartaccess/canvas/save",
        json={
            "template_id": template_id,
            "template_version": template_version,
            "device_id": "dev-1",
            "graph": _canvas_graph(),
        },
    )
    assert response.status_code == 400
    assert client.get("/api/smartaccess/templates").json()["items"] == []


def test_canvas_save_rejects_graph_of_another_device(
    fake_database,
    monkeypatch,
) -> None:
    """画布 JSON 的 device_id 与请求的 device_id 不一致时返回 400，且不落库。"""
    _install_canvas_and_template_services(fake_database, monkeypatch)
    client = TestClient(app)
    _sync_device(client)
    graph = _canvas_graph()
    graph["device_id"] = "dev-other"

    response = client.post(
        "/api/smartaccess/canvas/save",
        json={
            "template_id": "wf_mismatch",
            "template_version": "1.0.0",
            "device_id": "dev-1",
            "graph": graph,
        },
    )

    assert response.status_code == 400
    assert client.get("/api/smartaccess/templates").json()["items"] == []


def test_canvas_save_returns_422_for_anchor_issues(
    fake_database,
    monkeypatch,
) -> None:
    """校验不通过时保存返回 422，detail 是问题列表，且不落库。"""
    _install_canvas_and_template_services(fake_database, monkeypatch)
    client = TestClient(app)
    _sync_device(client)
    broken = _canvas_graph()
    broken["nodes"][1]["data"]["anchorId"] = "不存在的锚点"

    response = client.post(
        "/api/smartaccess/canvas/save",
        json={
            "template_id": "wf_bad_anchor",
            "template_version": "1.0.0",
            "device_id": "dev-1",
            "graph": broken,
        },
    )

    assert response.status_code == 422
    assert response.json()["detail"][0]["field"] == "anchorId"
    assert client.get("/api/smartaccess/templates").json()["items"] == []


def test_canvas_save_requires_device_control_permission(
    fake_database,
    monkeypatch,
) -> None:
    """用户令牌没有该设备的 control 权限时，保存云端模板返回 403，且不落库。"""
    _install_canvas_and_template_services(fake_database, monkeypatch)
    client = TestClient(app)
    _sync_device(client)
    context = _install_auth_user(monkeypatch, "u_nobody", "nobody")

    response = client.post(
        "/api/smartaccess/canvas/save",
        headers=context["headers"],
        json={
            "template_id": "wf_forbidden",
            "template_version": "1.0.0",
            "device_id": "dev-1",
            "graph": _canvas_graph(),
        },
    )

    assert response.status_code == 403
    listing = client.get(
        "/api/smartaccess/templates", headers=context["headers"]
    ).json()["items"]
    assert listing == []


def test_station_publish_cannot_overwrite_platform_template(
    fake_database,
    monkeypatch,
) -> None:
    """站端发布同「模板 ID + 版本 + 执行端」不能覆盖云端创建的模板；站端自己的模板仍可覆盖。"""
    _install_canvas_and_template_services(fake_database, monkeypatch)
    client = TestClient(app)
    _sync_device(client)
    saved = client.post(
        "/api/smartaccess/canvas/save",
        json={
            "template_id": "wf_conflict",
            "template_version": "1.0.0",
            "device_id": "dev-1",
            "graph": _canvas_graph(),
        },
    )
    assert saved.status_code == 200
    station_payload = {
        "template_id": "wf_conflict",
        "template_version": "1.0.0",
        "workflow_id": "wf_station",
        "name": "站端想覆盖",
        "anchor_profile": "dev-1",
        "source_device_id": "pc-workstation",
        "published_by": "station",
        "workflow": _workflow_payload(),
    }

    response = client.post("/api/smartaccess/templates/publish", json=station_payload)

    assert response.status_code == 409
    stored = client.get("/api/smartaccess/templates").json()["items"]
    assert [(item["template_id"], item["source"]) for item in stored] == [
        ("wf_conflict", "web")
    ]

    own_payload = {**station_payload, "template_id": "wf_station_own"}
    assert (
        client.post("/api/smartaccess/templates/publish", json=own_payload).status_code
        == 200
    )
    assert (
        client.post("/api/smartaccess/templates/publish", json=own_payload).status_code
        == 200
    )

"""SmartAccess 路由测试。"""

from types import SimpleNamespace

import mongomock
from fastapi.testclient import TestClient

from app.api.routes import smartaccess
from app.core import auth as auth_module
from app.core.config import get_settings
from app.repositories.device_permission_repository import (
    DevicePermissionRepository,
)
from app.repositories.identity_repository import UserRepository
from app.repositories.smartaccess_image_repository import (
    SmartAccessImageRepository,
)
from app.schemas.smartaccess import SmartAccessTemplatePublishRequest
from app.services.device_permission_service import DevicePermissionService
from app.services.smartaccess_image_service import SmartAccessImageService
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


def test_upload_device_image_route_stores_image(
    fake_database,
    tmp_path,
    monkeypatch,
) -> None:
    """验证设备图片上传接口保存文件并返回访问地址。"""
    service = SmartAccessImageService(SmartAccessImageRepository(fake_database))
    monkeypatch.setattr(smartaccess, "get_smartaccess_image_service", lambda: service)
    monkeypatch.setattr(get_settings().device_images, "image_dir", str(tmp_path))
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
    assert list(tmp_path.glob("smartaccess-device-*.png"))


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

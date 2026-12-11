"""网关级接口与应用装配测试：健康检查、设备清单、鉴权、重启恢复、到期清理线程。"""

import threading

import pytest
from fastapi.testclient import TestClient

from gateway.app import GATEWAY_VERSION, RetentionRunner
from gateway.config import ConfigError
from gateway.store import TaskStore
from gateway.tasks import TaskManager
from tests.support import build_app


def test_health_is_public_and_devices_require_token(tmp_path, monkeypatch) -> None:
    """健康检查不需要令牌；设备清单与设备接口没有令牌返回 40101，Bearer 与 API Key 都可以。"""
    monkeypatch.setenv("GATEWAY_TEST_TOKEN", "secret-token")
    app = build_app(tmp_path, token_env="GATEWAY_TEST_TOKEN")
    client = TestClient(app)

    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["data"] == {"status": "ok", "version": GATEWAY_VERSION}

    anonymous = client.get("/api/v1/devices")
    assert anonymous.status_code == 401
    assert anonymous.json()["code"] == 40101
    assert client.get("/d/demo-01/api/v1/device/info").status_code == 401

    bearer = client.get("/api/v1/devices", headers={"Authorization": "Bearer secret-token"})
    assert bearer.status_code == 200
    api_key = client.get("/api/v1/devices", headers={"X-API-Key": "secret-token"})
    assert api_key.status_code == 200
    wrong = client.get("/api/v1/devices", headers={"Authorization": "Bearer nope"})
    assert wrong.status_code == 401
    app.state.manager.shutdown(wait_seconds=0)


def test_devices_list_entries(tmp_path) -> None:
    """设备清单带齐平台发现所需的字段，info 与设备信息接口的内容一致。"""
    app = build_app(
        tmp_path,
        {
            "demo-01": {
                "package": "demo",
                "name": "示例设备一",
                "location": "A-101",
                "display_order": 2,
                "sim": True,
                "status_timeout_seconds": 2,
            }
        },
    )
    client = TestClient(app)

    body = client.get("/api/v1/devices").json()

    assert body["code"] == 0
    items = body["data"]["items"]
    assert len(items) == 1
    entry = items[0]
    assert entry["device_id"] == "demo-01"
    assert entry["device_type"] == "DemoSpectrometer"
    assert entry["vendor"] == "demo"
    assert entry["model"] == "Demo-1000"
    assert entry["name"] == "示例设备一"
    assert entry["location"] == "A-101"
    assert entry["category"] == "示例设备"
    assert entry["description"]
    assert entry["sim"] is True
    assert entry["display_order"] == 2
    assert entry["status_timeout_seconds"] == 2.0
    assert entry["base_path"] == "/d/demo-01"
    assert entry["info"] == client.get("/d/demo-01/api/v1/device/info").json()["data"]
    app.state.manager.shutdown(wait_seconds=0)


def test_auth_is_disabled_when_token_env_is_empty(tmp_path) -> None:
    """token_env 为空时不校验鉴权（仅限开发环境）。"""
    app = build_app(tmp_path, token_env="")
    client = TestClient(app)

    assert client.get("/api/v1/devices").status_code == 200
    assert client.get("/d/demo-01/api/v1/tasks").status_code == 200
    app.state.manager.shutdown(wait_seconds=0)


def test_missing_token_env_value_fails_startup(tmp_path, monkeypatch) -> None:
    """配置了 token_env 但环境变量未设置时，网关拒绝启动并点出变量名。"""
    monkeypatch.delenv("GATEWAY_TEST_TOKEN", raising=False)

    with pytest.raises(ConfigError) as exc_info:
        build_app(tmp_path, token_env="GATEWAY_TEST_TOKEN")

    assert "GATEWAY_TEST_TOKEN" in str(exc_info.value)


def test_devices_list_skips_device_whose_get_info_fails(tmp_path, monkeypatch) -> None:
    """两台设备里一台的 get_info 抛错时，清单接口仍返回 200 且只包含好的那台。"""
    app = build_app(
        tmp_path,
        {"demo-01": {"package": "demo"}, "demo-02": {"package": "demo"}},
    )

    def broken_info() -> dict:
        """模拟单台设备读取信息失败。"""
        raise RuntimeError("设备信息读取失败")

    monkeypatch.setattr(app.state.loaded_devices[0].device, "get_info", broken_info)
    client = TestClient(app)

    response = client.get("/api/v1/devices")

    assert response.status_code == 200
    items = response.json()["data"]["items"]
    assert [item["device_id"] for item in items] == ["demo-02"]
    app.state.manager.shutdown(wait_seconds=0)


def test_unexpected_route_error_returns_standard_envelope(tmp_path) -> None:
    """任意接口抛出未预期异常时，全局兜底返回 500 与 50001 标准包络。"""
    app = build_app(tmp_path)

    @app.get("/api/v1/_boom")
    def boom() -> dict:
        """测试用路由，直接抛未预期异常。"""
        raise RuntimeError("意外崩溃")

    client = TestClient(app, raise_server_exceptions=False)

    response = client.get("/api/v1/_boom")

    assert response.status_code == 500
    body = response.json()
    assert body["code"] == 50001
    assert body["message"] == "网关内部错误"
    assert body["data"] is None
    app.state.manager.shutdown(wait_seconds=0)


def test_disabled_instance_is_not_listed(tmp_path) -> None:
    """停用的实例不出现在清单里，也没有它的设备入口。"""
    app = build_app(
        tmp_path,
        {"demo-01": {"package": "demo"}, "demo-02": {"package": "demo", "enabled": False}},
    )
    client = TestClient(app)

    items = client.get("/api/v1/devices").json()["data"]["items"]
    assert [item["device_id"] for item in items] == ["demo-01"]
    assert client.get("/d/demo-02/api/v1/device/info").status_code == 404
    app.state.manager.shutdown(wait_seconds=0)


def test_restart_recovery_marks_unfinished_tasks(tmp_path) -> None:
    """用同一个账本再起一个应用时，上次没结束的任务标为失败并注明原因。"""
    store_path = str(tmp_path / "gateway.sqlite3")
    first = build_app(tmp_path, store_path=store_path)
    created = TestClient(first).post(
        "/d/demo-01/api/v1/tasks",
        json={"task_type": "measure", "params": {"sample": "S-001"}},
    ).json()["data"]
    assert created["status"] == "CREATED"
    first.state.manager.shutdown(wait_seconds=0)

    second = build_app(tmp_path, store_path=store_path)
    task = TestClient(second).get(f"/d/demo-01/api/v1/tasks/{created['task_id']}").json()["data"]

    assert task["status"] == "FAILED"
    assert task["error"] == {"code": "E-GATEWAY-01", "message": "网关重启，任务被中断"}
    second.state.manager.shutdown(wait_seconds=0)


def test_retention_runner_starts_once_and_stops() -> None:
    """到期清理线程能启动，重复启动不会多开线程，并且能停下。"""
    manager = TaskManager(TaskStore(":memory:"))
    runner = RetentionRunner(manager, retention_days=7)

    runner.start()
    runner.start()
    alive = sum(1 for thread in threading.enumerate() if thread.name == "task-retention")
    assert alive == 1
    assert runner.is_running is True

    runner.stop()

    assert runner.is_running is False
    manager.shutdown()

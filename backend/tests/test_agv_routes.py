"""AGV 接口测试：工站群查询、转运下发与取消、调度系统回调入口。"""

import mongomock
import pytest
from fastapi.testclient import TestClient

from app.agv import service as service_module
from app.agv.config import StationGroupConfig
from app.agv.registry import StationGroupRegistry
from app.agv.repository import AgvRobotStatusRepository, AgvTransportRepository
from app.agv.service import AgvTransportService
from app.agv.xinsong import TASK_ADD_PATH, TASK_DELETE_PATH, AgvSchedulerError, XinsongScheduler
from app.api.routes import agv as agv_routes
from app.core.config import get_settings
from app.repositories.device_permission_repository import DevicePermissionRepository
from app.repositories.identity_repository import UserRepository
from app.services.device_permission_service import DevicePermissionService
from main import app
from tests.test_agv_transport_service import GROUP, FakeScheduler

TEST_SECRET = "agv-route-test-secret"
GROUP_URL = "/api/agv/station-groups"
TRANSPORT_URL = "/api/agv/transports"
PAYLOAD = {
    "group_id": "lab_a",
    "source_station": "nmr_2278",
    "target_station": "pi_2278",
    "sample_id": "S-001",
    "owner": "shared",
}


class RecordingScheduler(FakeScheduler):
    """把每次请求记到类变量上的假调度系统，接口测试里跨实例读取。"""

    shared_posts: list[tuple[str, dict]] = []
    error: str | None = None

    def _post(self, path: str, payload: dict) -> dict:
        """记下请求；类变量上预设了错误时抛出。"""
        RecordingScheduler.shared_posts.append((path, payload))
        if RecordingScheduler.error:
            raise AgvSchedulerError(RecordingScheduler.error)
        return {"ErrMsg": "", "Result": "true"}


@pytest.fixture
def agv(monkeypatch):
    """给接口接上内存库、工站群配置与假调度系统。"""
    RecordingScheduler.shared_posts = []
    RecordingScheduler.error = None
    registry = StationGroupRegistry()
    registry.replace({"lab_a": StationGroupConfig.model_validate(GROUP)})
    database = mongomock.MongoClient()["agv_route_test"]
    service = AgvTransportService(
        AgvTransportRepository(database),
        AgvRobotStatusRepository(database),
        registry,
        scheduler_factory=RecordingScheduler,
    )
    monkeypatch.setattr(agv_routes, "get_agv_transport_service", lambda: service)
    monkeypatch.setattr(agv_routes, "get_station_group_registry", lambda: registry)
    permission_service = DevicePermissionService(
        DevicePermissionRepository(mongomock.MongoClient()["agv_route_permission"])
    )
    monkeypatch.setattr(agv_routes, "get_device_permission_service", lambda: permission_service)
    return service


def test_station_groups_list(agv) -> None:
    """工站群接口带出工站、取送点与小车。"""
    response = TestClient(app).get(GROUP_URL)

    assert response.status_code == 200
    group = response.json()["items"][0]
    assert group["group_id"] == "lab_a"
    assert [station["device_key"] for station in group["stations"]] == ["nmr_2278", "pi_2278"]
    assert group["stations"][0]["pick"] == {"point": 1001, "port": "*", "option_code": "1,1"}
    assert group["stations"][0]["name"] == "核磁"
    assert [item["serial"] for item in group["agvs"]] == ["1", "2"]
    assert group["agvs"][0]["status"] is None


def test_run_transport_and_track_progress(agv) -> None:
    """下发转运后可以用转运编号查进度、取消；回调走同一个入口。"""
    client = TestClient(app)

    created = client.post(TRANSPORT_URL, json={**PAYLOAD, "ref": {"run_id": "RUN-1", "node_id": "step-2"}})
    assert created.status_code == 200, created.text
    transport = created.json()
    assert transport["status"] == "SUBMITTED"
    assert transport["ref"] == {"run_id": "RUN-1", "node_id": "step-2"}
    assert RecordingScheduler.shared_posts[0][0] == TASK_ADD_PATH

    pick = transport["legs"]["pick"]["task_serial"]
    callback = client.post(f"/api/agv/callbacks/lab_a/task_arrive_target", json={"AGV_serial": 1, "target": 1001, "task_serial": pick})
    assert callback.json() == {
        "ErrMsg": "",
        "Result": "true",
        "data": {"AGV_serial": "1", "task_serial": pick},
    }
    detail = client.get(f"{TRANSPORT_URL}/{transport['transport_id']}").json()
    assert detail["status"] == "PICKING"

    listing = client.get(TRANSPORT_URL, params={"group_id": "lab_a"}).json()["items"]
    assert [item["transport_id"] for item in listing] == [transport["transport_id"]]

    canceled = client.post(f"{TRANSPORT_URL}/{transport['transport_id']}/cancel")
    assert canceled.status_code == 200
    assert canceled.json()["status"] == "CANCELING"
    assert RecordingScheduler.shared_posts[-1][0] == TASK_DELETE_PATH

    client.post(
        "/api/agv/callbacks/lab_a/task_cancel",
        json={"delete_task_count": 2, "sub_tasks": [{"AGV_serial": 1, "task_serial": serial} for serial in transport["task_serials"]]},
    )
    assert client.get(f"{TRANSPORT_URL}/{transport['transport_id']}").json()["status"] == "CANCELED"


def test_run_transport_validation_and_rejection(agv) -> None:
    """参数不合法 400、工站群不存在 404、调度系统不受理 502、转运不存在 404。"""
    client = TestClient(app)

    assert client.post(TRANSPORT_URL, json={**PAYLOAD, "action": "return_home"}).status_code == 400
    assert client.post(TRANSPORT_URL, json={**PAYLOAD, "group_id": "nope"}).status_code == 404
    assert client.post(TRANSPORT_URL, json={**PAYLOAD, "timeout_seconds": 0}).status_code == 422
    assert client.get(f"{TRANSPORT_URL}/AGV-NOPE").status_code == 404
    assert client.post(f"{TRANSPORT_URL}/AGV-NOPE/cancel").status_code == 404

    RecordingScheduler.error = "点位不存在"
    rejected = client.post(TRANSPORT_URL, json=PAYLOAD)
    assert rejected.status_code == 502
    assert "点位不存在" in rejected.json()["detail"]


def test_run_transport_requires_control_permission(agv, monkeypatch) -> None:
    """开启鉴权后，对起终点工站没有控制权限的用户不能下发，也不能取消。"""
    import app.repositories.identity_repository as identity_repo
    from app.core import auth as auth_module

    monkeypatch.setattr(get_settings().auth, "enabled", True)
    monkeypatch.setattr(get_settings().auth, "secret", TEST_SECRET)
    monkeypatch.setattr(identity_repo, "_USER_CLIENT", mongomock.MongoClient())
    UserRepository.get_collection().insert_one(
        {"user_id": "u_agv", "username": "agv_user", "role": "user", "status": "active", "organization": "", "password_hash": "x"}
    )
    UserRepository.get_collection().insert_one(
        {"user_id": "u_agv_admin", "username": "agv_admin", "role": "admin", "status": "active", "organization": "", "password_hash": "x"}
    )
    token = auth_module.generate_access_token("u_agv", "agv_user", "user")
    admin_token = auth_module.generate_access_token("u_agv_admin", "agv_admin", "admin")
    client = TestClient(app)

    denied = client.post(TRANSPORT_URL, json=PAYLOAD, headers={"Authorization": f"Bearer {token}"})
    assert denied.status_code == 403
    assert RecordingScheduler.shared_posts == []

    granted = client.post(
        TRANSPORT_URL, json=PAYLOAD, headers={"Authorization": f"Bearer {admin_token}"}
    ).json()
    assert granted["status"] == "SUBMITTED"
    denied_cancel = client.post(
        f"{TRANSPORT_URL}/{granted['transport_id']}/cancel", headers={"Authorization": f"Bearer {token}"}
    )
    assert denied_cancel.status_code == 403


def test_callback_entries_and_token(agv, monkeypatch) -> None:
    """原始路径能自动归到唯一的工站群；查不到的任务回失败；配了密钥就要校验。"""
    client = TestClient(app)
    transport = client.post(TRANSPORT_URL, json=PAYLOAD).json()
    pick = transport["legs"]["pick"]["task_serial"]

    vendor_path = client.post(
        "/api/v1/xinsong/task_finish",
        json={"AGV_serial": "1", "task_serial": pick, "finish_type": 1},
    )
    assert vendor_path.json()["Result"] == "true"
    assert client.get(f"{TRANSPORT_URL}/{transport['transport_id']}").json()["status"] == "PICKED"

    unknown = client.post("/api/v1/xinsong/task_finish", json={"AGV_serial": "1", "task_serial": "AGV-NOPE-P"})
    assert unknown.json()["Result"] == "false"
    assert client.post("/api/v1/xinsong/brand_new", content="not json").json()["Result"] == "true"
    assert client.post("/api/agv/callbacks/nope/task_finish", json={}).json()["Result"] == "false"

    group = agv._registry.get("lab_a")
    monkeypatch.setattr(
        group.scheduler,
        "callback_token_env",
        "AGV_CALLBACK_TOKEN",
    )
    monkeypatch.setenv("AGV_CALLBACK_TOKEN", TEST_SECRET)
    drop = transport["legs"]["drop"]["task_serial"]
    body = {"AGV_serial": "1", "task_serial": drop, "finish_type": 1}
    assert client.post("/api/v1/xinsong/task_finish", json=body).status_code == 401
    assert (
        client.post(
            "/api/v1/xinsong/task_finish",
            json=body,
            headers={"X-AGV-Token": TEST_SECRET},
        ).json()["Result"]
        == "true"
    )
    assert client.get(f"{TRANSPORT_URL}/{transport['transport_id']}").json()["status"] == "SUCCEEDED"


def test_registry_autoload_can_be_disabled(monkeypatch) -> None:
    """测试环境默认不读本机的工站群配置，接口返回空列表而不是报错。"""
    monkeypatch.setattr(agv_routes, "get_station_group_registry", lambda: StationGroupRegistry())
    monkeypatch.setattr(
        agv_routes,
        "get_agv_transport_service",
        lambda: AgvTransportService(
            AgvTransportRepository(mongomock.MongoClient()["x"]),
            AgvRobotStatusRepository(mongomock.MongoClient()["x"]),
            StationGroupRegistry(),
            scheduler_factory=RecordingScheduler,
        ),
    )

    response = TestClient(app).get(GROUP_URL)

    assert response.status_code == 200
    assert response.json() == {"items": []}


def test_runtime_builds_agv_services(monkeypatch) -> None:
    """运行时能装配出工站群配置表、转运服务与扫描器，扫描器没启动时也能安全停止。"""
    from app.runtime import (
        get_agv_transport_service,
        get_agv_transport_sweeper,
        get_station_group_registry,
    )

    for getter in (get_agv_transport_service, get_agv_transport_sweeper, get_station_group_registry):
        getter.cache_clear()
    monkeypatch.setenv("STATION_GROUPS_CONFIG", "E:/no-such-dir/station_groups.yaml")
    monkeypatch.setenv("STATION_GROUPS_AUTO_LOAD", "0")

    assert get_station_group_registry().is_loaded is True
    assert get_station_group_registry().list() == {}
    assert isinstance(get_agv_transport_service(), AgvTransportService)
    sweeper = get_agv_transport_sweeper()
    sweeper.stop()
    assert sweeper._thread is None

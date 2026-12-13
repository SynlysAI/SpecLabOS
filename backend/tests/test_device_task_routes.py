"""同步执行设备任务的接口测试。"""

import mongomock
import pytest
from fastapi.testclient import TestClient

import app.repositories.identity_repository as identity_repo
from app.adapters import standard_api_adapter
from app.adapters.standard_api_client import StandardApiError
from app.adapters.standard_api_config import unregister_standard_device
from app.adapters.standard_capabilities import standard_capability_keys
from app.adapters.standard_onboarding import onboard_standard_device
from app.api.routes import devices
from app.core import auth as auth_module
from app.core.config import get_settings
from app.devices import load_builtin_devices
from app.devices.registry import unregister_capability, unregister_device
from app.repositories.device_permission_repository import DevicePermissionRepository
from app.repositories.identity_repository import UserRepository
from app.services.device_permission_service import DevicePermissionService
from main import app

DEVICE_ID = "ui-demo-01"
TASK_URL = f"/api/devices/{DEVICE_ID}/tasks/run"
FOCUS_PAYLOAD = {"task_type": "camera_focus", "params": {"rt": 8000, "rb": 5000, "s": 3}}
TEST_SECRET = "task-route-test-secret"


class FakeStandardClient:
    """记录调用的假标准客户端，按预设返回任务对象。"""

    def __init__(
        self, *, final_status: str = "COMPLETED", error=None, result_ready: bool = True
    ) -> None:
        """初始化假客户端。

        Args:
            final_status: 查询任务时返回的状态。
            error: 任务失败时的错误信息。
            result_ready: 查询任务时返回的结果就绪标记。
        """
        self.final_status = final_status
        self.error = error
        self.result_ready = result_ready
        self.results_error: StandardApiError | None = None
        self.results_calls = 0
        self.created: list[dict] = []
        self.actions: list[str] = []

    def create_task(self, payload: dict) -> dict:
        """记下下发内容，返回任务 ID。

        Args:
            payload: 下发给设备的任务内容。

        Returns:
            刚创建的任务对象。
        """
        self.created.append(payload)
        return {"task_id": "T-FAKE00000001", "status": "RUNNING"}

    def get_task(self, task_id: str) -> dict:
        """按预设返回任务状态。

        Args:
            task_id: 设备侧任务 ID。

        Returns:
            任务对象。
        """
        return {
            "task_id": task_id,
            "status": self.final_status,
            "error": self.error,
            "result_ready": self.result_ready,
        }

    def get_task_results(self, task_id: str) -> dict:
        """返回一份结果。

        Args:
            task_id: 设备侧任务 ID。

        Returns:
            任务结果对象。

        Raises:
            StandardApiError: 预设了取结果错误时抛出。
        """
        self.results_calls += 1
        if self.results_error is not None:
            raise self.results_error
        return {
            "task_id": task_id,
            "status": self.final_status,
            "metrics": [],
            "data": {"focused": True},
            "file_ids": [],
        }

    def task_action(self, action: str, task_id: str) -> dict:
        """记下控制动作。

        Args:
            action: 控制动作名。
            task_id: 设备侧任务 ID。

        Returns:
            动作执行后的任务对象。
        """
        self.actions.append(action)
        return {"task_id": task_id, "status": "CANCELED"}


@pytest.fixture
def fake_client(monkeypatch):
    """把接口用的标准客户端换成假的。"""
    load_builtin_devices()
    client = FakeStandardClient()
    monkeypatch.setattr(devices, "build_standard_client", lambda device_key: client)
    return client


@pytest.fixture
def standard_device():
    """登记一台标准接口设备，用完注销。"""
    onboard_standard_device(device_id=DEVICE_ID, vendor="uidemo", category="界面任务样例")
    yield DEVICE_ID
    unregister_device(DEVICE_ID)
    for key in standard_capability_keys("uidemo"):
        unregister_capability(key)
    unregister_standard_device(DEVICE_ID)


def test_run_task_returns_result(fake_client, standard_device) -> None:
    """同步执行到结束，返回任务编号、状态与结果数据。"""
    response = TestClient(app).post(TASK_URL, json=FOCUS_PAYLOAD)

    assert response.status_code == 200, response.text
    assert response.json() == {
        "task_id": "T-FAKE00000001",
        "status": "COMPLETED",
        "result": {"focused": True},
    }
    created = fake_client.created[0]
    assert created["task_type"] == "camera_focus"
    assert created["params"] == {"rt": 8000, "rb": 5000, "s": 3}
    assert created["auto_start"] is True
    assert created["client_task_id"].startswith("ui-") and len(created["client_task_id"]) == 15
    assert created["remark"].startswith("界面直接执行：")


def test_run_task_requires_control_permission(fake_client, standard_device, monkeypatch) -> None:
    """开启鉴权后，对设备没有控制权限的用户不能执行任务。"""
    monkeypatch.setattr(get_settings().auth, "enabled", True)
    monkeypatch.setattr(get_settings().auth, "secret", TEST_SECRET)
    monkeypatch.setattr(identity_repo, "_USER_CLIENT", mongomock.MongoClient())
    permission_service = DevicePermissionService(
        DevicePermissionRepository(mongomock.MongoClient()["task_route_test"])
    )
    monkeypatch.setattr(devices, "get_device_permission_service", lambda: permission_service)
    UserRepository.get_collection().insert_one(
        {
            "user_id": "u_task",
            "username": "task_user",
            "role": "user",
            "status": "active",
            "organization": "",
            "password_hash": "x",
        }
    )
    token = auth_module.generate_access_token("u_task", "task_user", "user")

    response = TestClient(app).post(TASK_URL, json=FOCUS_PAYLOAD, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 403
    assert fake_client.created == []


def test_run_task_rejects_unknown_and_non_standard_devices(fake_client) -> None:
    """设备不存在返回 404；不是标准接口设备的返回 400，都不会去下发。"""
    from app.devices.registry import register_device, unregister_device
    from app.domain.device import DeviceResource

    client = TestClient(app)
    register_device(
        DeviceResource(
            device_id="non-std-demo",
            name="非标准设备",
            category="测试",
            adapter_type="local",
        )
    )
    try:
        unknown = client.post("/api/devices/no-such-device/tasks/run", json={"task_type": "x"})
        builtin = client.post("/api/devices/non-std-demo/tasks/run", json={"task_type": "x"})
    finally:
        unregister_device("non-std-demo")

    assert unknown.status_code == 404
    assert builtin.status_code == 400
    assert "不是标准接口设备" in builtin.json()["detail"]
    assert fake_client.created == []


def test_run_task_reports_device_failure_as_502(fake_client, standard_device) -> None:
    """任务在设备上失败时返回 502，说明里带设备给的错误信息。"""
    fake_client.final_status = "FAILED"
    fake_client.error = {"code": "E-DEVICE-01", "message": "示例故障：缺试剂"}

    response = TestClient(app).post(TASK_URL, json=FOCUS_PAYLOAD)

    assert response.status_code == 502
    assert response.json()["detail"] == "任务FAILED：示例故障：缺试剂"


def test_run_task_times_out_with_504_and_stops_device_task(
    fake_client, standard_device, monkeypatch
) -> None:
    """等不到任务结束返回 504，并按约定停止设备上的任务。"""
    fake_client.final_status = "RUNNING"
    clock = {"now": 1000.0}

    def advance(seconds: float) -> None:
        """不真等，只把假时钟往前拨。"""
        clock["now"] += max(seconds, 1.0) + 1.0

    monkeypatch.setattr(standard_api_adapter, "_clock", lambda: clock["now"])
    monkeypatch.setattr(standard_api_adapter, "_sleep", advance)

    response = TestClient(app).post(
        TASK_URL, json={**FOCUS_PAYLOAD, "timeout_seconds": 30}
    )

    assert response.status_code == 504
    assert "超时" in response.json()["detail"]
    assert fake_client.actions == ["stop"]


def test_run_task_reports_result_fetch_failure_as_502(fake_client, standard_device) -> None:
    """任务已完成但取结果时设备报错，返回 502，说明里带设备给的错误信息。"""
    fake_client.results_error = StandardApiError(
        "设备接口返回错误：HTTP 500（/tasks/T-1/results）"
    )

    response = TestClient(app).post(TASK_URL, json=FOCUS_PAYLOAD)

    assert response.status_code == 502
    assert (
        response.json()["detail"]
        == "任务已完成，但取结果失败：设备接口返回错误：HTTP 500（/tasks/T-1/results）"
    )


def test_run_task_returns_empty_result_when_not_ready(fake_client, standard_device) -> None:
    """任务已完成但没有结果时返回空结果，不去调取结果接口。"""
    fake_client.result_ready = False

    response = TestClient(app).post(TASK_URL, json=FOCUS_PAYLOAD)

    assert response.status_code == 200, response.text
    assert response.json() == {
        "task_id": "T-FAKE00000001",
        "status": "COMPLETED",
        "result": {},
    }
    assert fake_client.results_calls == 0


def test_run_task_rejects_blank_task_type_and_too_small_timeout(
    fake_client, standard_device
) -> None:
    """task_type 为纯空白或 timeout_seconds 小于 1 时返回 422。"""
    client = TestClient(app)

    blank_type = client.post(TASK_URL, json={"task_type": "   "})
    small_timeout = client.post(
        TASK_URL, json={"task_type": "camera_focus", "timeout_seconds": 0.5}
    )

    assert blank_type.status_code == 422
    assert small_timeout.status_code == 422
    assert fake_client.created == []

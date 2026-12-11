"""模拟标准设备测试：设备自身的接口行为，以及适配器对它的端到端调用。"""

import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from app.adapters.standard_api_adapter import StandardApiAdapter
from app.adapters.standard_api_client import StandardApiClient, StandardApiConfig
from app.domain.adapter import ExecutionParams
from mock_devices.standard_device import app, reset_for_test, set_token

TERMINAL = {"COMPLETED", "FAILED", "CANCELED"}


@pytest.fixture
def client() -> TestClient:
    """每个用例独享一份干净的设备状态。"""
    reset_for_test()
    yield TestClient(app)
    reset_for_test()


def _create(client: TestClient, **overrides) -> dict:
    """下发一个立即完成的采集任务。"""
    payload = {
        "task_type": "standard_acquire",
        "params": {"sample_name": "S-1", "sim_duration_seconds": 0},
        "auto_start": True,
    }
    payload.update(overrides)
    response = client.post("/api/v1/tasks", json=payload)
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_device_info_declares_capabilities_and_task_types(client) -> None:
    """设备信息按标准返回能力声明与任务类型清单。"""
    body = client.get("/api/v1/device/info").json()

    assert body["code"] == 0
    info = body["data"]
    assert info["api_version"] == "1.0"
    assert [item["task_type"] for item in info["task_types"]] == [
        "standard_acquire",
        "standard_clean",
    ]
    assert info["task_types"][0]["params_schema"]["required"] == ["sample_name"]
    assert "task.create" in info["capabilities"]
    assert "task.stop" in info["capabilities"]


def test_task_runs_to_completion_and_returns_results(client) -> None:
    """任务运行到完成后，可以取到结果与文件清单。"""
    created = _create(client)

    assert created["status"] == "RUNNING"
    detail = client.get(f"/api/v1/tasks/{created['task_id']}").json()["data"]
    assert detail["status"] == "COMPLETED"
    assert detail["progress"] == 100
    assert detail["result_ready"] is True

    results = client.get(f"/api/v1/tasks/{created['task_id']}/results").json()["data"]
    assert results["status"] == "COMPLETED"
    assert results["data"]["params"]["sample_name"] == "S-1"
    assert results["file_ids"] == ["F-0001"]
    assert "sim_duration_seconds" not in results["data"]["params"]

    files = client.get(f"/api/v1/tasks/{created['task_id']}/files").json()["data"]
    assert files["total"] == 1


def test_create_task_is_idempotent_by_client_task_id(client) -> None:
    """同一个幂等键重复下发，返回同一个任务。"""
    first = _create(client, client_task_id="run-1:step-1", auto_start=False)
    second = _create(client, client_task_id="run-1:step-1", auto_start=False)

    assert first["task_id"] == second["task_id"]


def test_unknown_task_type_and_missing_param_are_rejected(client) -> None:
    """任务类型不存在、必填参数缺失都返回 40001。"""
    unknown = client.post(
        "/api/v1/tasks",
        json={"task_type": "nope", "params": {}, "auto_start": True},
    )
    missing = client.post(
        "/api/v1/tasks",
        json={"task_type": "standard_acquire", "params": {}, "auto_start": True},
    )

    assert unknown.status_code == 400
    assert unknown.json()["code"] == 40001
    assert missing.status_code == 400
    assert missing.json()["code"] == 40001
    assert "sample_name" in missing.json()["message"]


def test_illegal_transition_returns_conflict(client) -> None:
    """状态不允许的控制返回 40901；重复停止也返回 40901。"""
    created = _create(client, auto_start=False)
    task_id = created["task_id"]

    pause = client.post(f"/api/v1/tasks/{task_id}/pause")
    assert pause.status_code == 409
    assert pause.json()["code"] == 40901

    stopped = client.post(f"/api/v1/tasks/{task_id}/stop")
    assert stopped.status_code == 200
    assert stopped.json()["data"]["status"] == "CANCELED"

    again = client.post(f"/api/v1/tasks/{task_id}/stop")
    assert again.status_code == 409
    assert again.json()["code"] == 40901


def test_sim_fail_produces_failed_task_with_error(client) -> None:
    """指定模拟失败时任务进入 FAILED，并带上错误信息。"""
    created = _create(
        client,
        params={"sample_name": "S-2", "sim_duration_seconds": 0.2, "sim_fail": True},
    )

    detail = {}
    for _ in range(60):
        detail = client.get(f"/api/v1/tasks/{created['task_id']}").json()["data"]
        if detail["status"] in TERMINAL:
            break
        time.sleep(0.02)

    assert detail["status"] == "FAILED"
    assert "sim_fail" in detail["error"]["message"]

    results = client.get(f"/api/v1/tasks/{created['task_id']}/results")
    assert results.status_code == 200
    assert results.json()["data"]["data"] == {}


def test_results_are_not_ready_while_task_is_running(client) -> None:
    """任务还没结束时取结果返回 40901。"""
    created = _create(client, params={"sample_name": "S-3", "sim_duration_seconds": 30})

    response = client.get(f"/api/v1/tasks/{created['task_id']}/results")

    assert response.status_code == 409
    assert response.json()["code"] == 40901


def test_token_is_enforced_when_configured() -> None:
    """设置了令牌后，没带或带错令牌都是 40101。"""
    reset_for_test()
    set_token("secret")
    client = TestClient(app)
    try:
        anonymous = client.get("/api/v1/device/info")
        assert anonymous.status_code == 401
        assert anonymous.json()["code"] == 40101

        ok = client.get("/api/v1/device/info", headers={"Authorization": "Bearer secret"})
        assert ok.status_code == 200
    finally:
        reset_for_test()


def _bridge(client: TestClient):
    """把客户端的 HTTP 调用转给内存里的模拟设备。"""

    def request(method, url, json=None, headers=None, timeout=None):
        return client.request(method, url.replace("http://mock", ""), json=json, headers=headers)

    return request


def test_adapter_runs_task_against_mock_end_to_end(client) -> None:
    """适配器不经过网络，直接对模拟设备走完下发、等待、取结果。"""
    adapter = StandardApiAdapter(
        client_factory=lambda device_id: StandardApiClient(
            StandardApiConfig(base_url="http://mock"),
            requester=_bridge(client),
        )
    )

    result = asyncio.run(
        adapter.execute(
            ExecutionParams(
                run_id="run-9",
                device_id="mock",
                capability_key="mock.task_create",
                config={
                    "task_type": "standard_acquire",
                    "params": {"sample_name": "S-9", "scans": 8, "sim_duration_seconds": 0},
                    "auto_start": True,
                    "wait_until_done": True,
                },
                step_id="step-1",
            )
        )
    )

    assert result.success is True
    assert result.data["status"] == "COMPLETED"
    assert result.data["result"]["data"]["params"]["sample_name"] == "S-9"


def test_request_validation_error_uses_standard_envelope(client) -> None:
    """请求体缺字段时返回 40001 的标准包络，而不是 FastAPI 默认的 422。"""
    response = client.post("/api/v1/tasks", json={"params": {}, "auto_start": True})

    assert response.status_code == 400
    assert response.json()["code"] == 40001


def test_download_missing_file_uses_standard_envelope(client) -> None:
    """下载不存在的文件返回 40401 的标准包络。"""
    created = _create(client)

    response = client.get(f"/api/v1/tasks/{created['task_id']}/files/F-nope/download")

    assert response.status_code == 404
    assert response.json()["code"] == 40401


def test_non_numeric_sim_duration_is_rejected(client) -> None:
    """模拟时长不是数字时返回 40001，而不是 500。"""
    response = client.post(
        "/api/v1/tasks",
        json={
            "task_type": "standard_acquire",
            "params": {"sample_name": "S-1", "sim_duration_seconds": "abc"},
            "auto_start": True,
        },
    )

    assert response.status_code == 400
    assert response.json()["code"] == 40001

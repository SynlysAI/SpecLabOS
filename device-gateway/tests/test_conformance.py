"""标准一致性测试：把 SLS-PR-01 第 6 章的 L0 自检清单写成用例，对每个设备包跑一遍。

设备包都以模拟模式加载，不连硬件。新增设备包时在 TARGETS 里加一行即可。
"""

import shutil
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from gateway.app import create_app
from gateway.loader import load_package
from tests.support import ROOT_DIR, TEMPLATE_DIR, write_config

TERMINAL = ("COMPLETED", "FAILED", "CANCELED")
DEVICE_STATES = ("IDLE", "BUSY", "MAINTENANCE", "ERROR")
ENVELOPE_KEYS = {"code", "message", "data", "timestamp"}

# 包目录、实例配置的附加内容、用来验证下发的任务类型、任务参数
TARGETS = [
    pytest.param((TEMPLATE_DIR, {}, "measure", {"sample": "S-1"}), id="template"),
    pytest.param(
        (
            ROOT_DIR / "devices" / "raman",
            {},
            "capture",
            {"req_id": "R-1", "capture": {"explore_time": 5}},
        ),
        id="raman",
    ),
]


@pytest.fixture(params=TARGETS)
def conformance(request, tmp_path, monkeypatch):
    """按参数装配一个模拟模式的网关，并开启令牌鉴权。"""
    package_dir, instance_extra, task_type, params = request.param
    # 加载一次，包不合法时在这里就报出来
    load_package(Path(package_dir))
    devices_dir = tmp_path / "devices"
    shutil.copytree(package_dir, devices_dir / "pkg")
    monkeypatch.setenv("CONFORMANCE_TOKEN", "conformance-secret")
    config_file = write_config(
        tmp_path / "gateway.yaml",
        {"device-under-test": {"package": "pkg", "sim": True, **instance_extra}},
        token_env="CONFORMANCE_TOKEN",
    )
    app = create_app(config_file, devices_dir=devices_dir, start_background=False)
    yield SimpleNamespace(
        client=TestClient(app),
        auth={"Authorization": "Bearer conformance-secret"},
        prefix="/d/device-under-test/api/v1",
        task_type=task_type,
        params=params,
    )
    app.state.manager.shutdown(wait_seconds=0)


def _create(conformance, **extra):
    """按目标登记的任务类型下发一个任务，返回响应。"""
    payload = {
        "task_type": conformance.task_type,
        "params": conformance.params,
        "auto_start": True,
        **extra,
    }
    return conformance.client.post(
        f"{conformance.prefix}/tasks", json=payload, headers=conformance.auth
    )


def _wait_terminal(conformance, task_id: str) -> dict:
    """轮询到任务进入终态。"""
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        response = conformance.client.get(
            f"{conformance.prefix}/tasks/{task_id}", headers=conformance.auth
        )
        task = response.json()["data"]
        if task["status"] in TERMINAL:
            return task
        time.sleep(0.02)
    raise AssertionError("等待任务进入终态超时")


def _required_params(conformance) -> list[str]:
    """从设备信息里读出目标任务的必填参数。"""
    info = conformance.client.get(
        f"{conformance.prefix}/device/info", headers=conformance.auth
    ).json()["data"]
    spec = next(
        item for item in info["task_types"] if item["task_type"] == conformance.task_type
    )
    return list(spec["params_schema"].get("required") or [])


def test_device_info_is_complete(conformance) -> None:
    """设备信息带齐标准 4.1 节的字段，能力声明里只有网关实现的那四个。"""
    response = conformance.client.get(
        f"{conformance.prefix}/device/info", headers=conformance.auth
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["device_id"] == "device-under-test"
    for field in ("vendor", "model", "serial_number", "firmware_version"):
        assert data[field]
    assert data["api_version"] == "1.0"
    assert set(data["capabilities"]) <= {"task.create", "task.stop", "task.start", "task.list"}
    assert {"task.create", "task.stop"} <= set(data["capabilities"])
    assert data["support_callback"] is False
    assert data["support_queue"] is False
    assert data["task_types"]
    for task_type in data["task_types"]:
        assert task_type["task_type"] and task_type["name"]
        assert isinstance(task_type["params_schema"], dict)
    registered = [item["task_type"] for item in data["task_types"]]
    assert conformance.task_type in registered


def test_device_status_is_valid_and_quick(conformance) -> None:
    """设备状态接口响应带合法状态，并且在 1 秒内返回。"""
    started = time.monotonic()
    response = conformance.client.get(
        f"{conformance.prefix}/device/status", headers=conformance.auth
    )

    assert time.monotonic() - started < 1
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["status"] in DEVICE_STATES
    assert data["device_id"] == "device-under-test"
    assert "current_task_id" in data
    assert data["updated_at"]


def test_create_task_returns_task_and_rejects_bad_params(conformance) -> None:
    """合法下发返回任务对象；缺必填参数返回 40001 且说明可读。"""
    created = _create(conformance)
    assert created.status_code == 200
    task = created.json()["data"]
    assert task["task_id"].startswith("T-")
    assert task["task_type"] == conformance.task_type
    assert task["params"] == conformance.params
    for field in (
        "client_task_id",
        "status",
        "progress",
        "step",
        "eta",
        "error",
        "created_at",
        "started_at",
        "ended_at",
        "result_ready",
    ):
        assert field in task

    broken = conformance.client.post(
        f"{conformance.prefix}/tasks",
        json={"task_type": conformance.task_type, "params": {}},
        headers=conformance.auth,
    )
    assert broken.status_code == 400
    assert broken.json()["code"] == 40001
    expected = "任务参数不合法：缺少必填参数 " + ", ".join(_required_params(conformance))
    assert broken.json()["message"] == expected

    unknown = conformance.client.post(
        f"{conformance.prefix}/tasks",
        json={"task_type": "no-such-type", "params": {}},
        headers=conformance.auth,
    )
    assert unknown.status_code == 400
    assert unknown.json()["code"] == 40001


def test_create_task_is_idempotent_on_client_task_id(conformance) -> None:
    """同一幂等键重复提交返回同一个任务，不新建。"""
    first = _create(conformance, client_task_id="conformance-run-1").json()["data"]
    _wait_terminal(conformance, first["task_id"])
    second = _create(conformance, client_task_id="conformance-run-1").json()["data"]

    assert second["task_id"] == first["task_id"]
    listed = conformance.client.get(
        f"{conformance.prefix}/tasks", params={"task_type": conformance.task_type}, headers=conformance.auth
    ).json()["data"]
    assert listed["total"] == 1


def test_task_completes_and_results_follow_contract(conformance) -> None:
    """自动启动的任务进入终态；结果接口的结构符合标准 4.6 节。"""
    task_id = _create(conformance).json()["data"]["task_id"]

    task = _wait_terminal(conformance, task_id)
    assert task["status"] == "COMPLETED"
    assert task["result_ready"] is True
    assert task["progress"] == 100

    results = conformance.client.get(
        f"{conformance.prefix}/tasks/{task_id}/results", headers=conformance.auth
    )
    assert results.status_code == 200
    data = results.json()["data"]
    assert data["task_id"] == task_id
    assert data["status"] == "COMPLETED"
    assert isinstance(data["metrics"], list)
    assert isinstance(data["data"], dict)
    assert isinstance(data["file_ids"], list)


def test_stop_answers_within_3s_and_task_becomes_canceled(conformance) -> None:
    """停止接口 3 秒内响应，被停止的任务转为 CANCELED，不会再接受启动。"""
    task_id = _create(conformance, auto_start=False).json()["data"]["task_id"]

    started = time.monotonic()
    stopped = conformance.client.post(
        f"{conformance.prefix}/tasks/{task_id}/stop", headers=conformance.auth
    )
    assert time.monotonic() - started < 3
    assert stopped.status_code == 200
    task = _wait_terminal(conformance, task_id)
    assert task["status"] == "CANCELED"
    assert task["error"] and task["error"]["message"]

    restart = conformance.client.post(
        f"{conformance.prefix}/tasks/{task_id}/start", headers=conformance.auth
    )
    assert restart.status_code == 409
    assert restart.json()["code"] == 40901


@pytest.mark.parametrize(
    "method, path, status, code",
    [
        ("get", "/device/info", 200, 0),
        ("get", "/device/status", 200, 0),
        ("get", "/tasks", 200, 0),
        ("get", "/tasks/T-NOPE00000000", 404, 40401),
        ("post", "/tasks/T-NOPE00000000/start", 404, 40401),
        ("post", "/tasks/T-NOPE00000000/pause", 405, 41001),
        ("post", "/tasks/T-NOPE00000000/resume", 405, 41001),
        ("get", "/methods", 405, 41001),
    ],
)
def test_every_route_uses_the_envelope(conformance, method, path, status, code) -> None:
    """所有 JSON 接口都用统一包络，错误码符合标准 2.4 节。"""
    response = getattr(conformance.client, method)(
        f"{conformance.prefix}{path}", headers=conformance.auth
    )

    assert response.status_code == status
    body = response.json()
    assert ENVELOPE_KEYS <= set(body)
    assert body["code"] == code
    assert body["timestamp"]


def test_anonymous_requests_are_rejected(conformance) -> None:
    """开启令牌后，不带令牌的请求返回 40101。"""
    response = conformance.client.get(f"{conformance.prefix}/device/info")

    assert response.status_code == 401
    assert response.json()["code"] == 40101


def test_file_endpoints_exist(conformance) -> None:
    """文件列表接口存在，返回标准 2.6 节的分页结构。"""
    task_id = _create(conformance).json()["data"]["task_id"]
    _wait_terminal(conformance, task_id)

    response = conformance.client.get(
        f"{conformance.prefix}/tasks/{task_id}/files", headers=conformance.auth
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert {"items", "page", "page_size", "total"} <= set(data)
    for item in data["items"]:
        for field in ("file_id", "name", "format", "size", "created_at"):
            assert field in item


def test_devices_list_matches_device_info(conformance) -> None:
    """设备清单里的条目与设备自己的信息接口一致，入口路径可用。"""
    response = conformance.client.get("/api/v1/devices", headers=conformance.auth)

    assert response.status_code == 200
    items = response.json()["data"]["items"]
    assert [item["device_id"] for item in items] == ["device-under-test"]
    entry = items[0]
    assert entry["base_path"] == "/d/device-under-test"
    assert entry["vendor"] and entry["category"] and entry["device_type"]
    info = conformance.client.get(
        f"{conformance.prefix}/device/info", headers=conformance.auth
    ).json()["data"]
    assert entry["info"] == info

"""标准一致性测试：把 SLS-PR-01 第 6 章的 L0 自检清单写成用例，对每个设备包跑一遍。

设备包都以模拟模式加载，不连硬件。新增设备包时在 TARGETS 里加一行即可。
"""

import shutil
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from app.device_gateway.loader import load_package
from tests.device_gateway.support import DEVICES_DIR, TEMPLATE_DIR, build_app

TERMINAL = ("COMPLETED", "FAILED", "CANCELED")
DEVICE_STATES = ("IDLE", "BUSY", "MAINTENANCE", "ERROR")
ENVELOPE_KEYS = {"code", "message", "data", "timestamp"}


def _target(
    package_dir: Path,
    task_type: str,
    params: dict,
    *,
    long_task: tuple[str, dict] | None = None,
    failing_task: tuple[str, dict] | None = None,
    files_task: tuple[str, dict] | None = None,
) -> tuple:
    """把一个设备包在一致性测试里要用的信息打成一个元组。

    Args:
        package_dir: 设备包目录。
        task_type: 用来验证下发的瞬时任务类型。
        params: 该任务的参数。
        long_task: 耗时任务及其参数，用来验证停止执行中的任务；没有时为 None。
        failing_task: 必然失败的任务及其参数，用来验证失败时带错误信息；没有时为 None。
        files_task: 会产生结果文件的任务及其参数，用来验证文件下载；没有时为 None。

    Returns:
        给夹具解包用的元组。
    """
    return (package_dir, {}, task_type, params, long_task, failing_task, files_task)


TARGETS = [
    pytest.param(
        _target(
            TEMPLATE_DIR,
            "measure",
            {"sample": "S-1"},
            long_task=("long_run", {"seconds": 5}),
            failing_task=("fail", {}),
            files_task=("export_report", {}),
        ),
        id="template",
    ),
    pytest.param(
        _target(
            DEVICES_DIR / "demo",
            "measure",
            {"sample": "S-1"},
            long_task=("long_run", {"seconds": 5}),
            failing_task=("fail", {}),
            files_task=("export_report", {}),
        ),
        id="demo",
    ),
    pytest.param(
        _target(
            DEVICES_DIR / "raman",
            "capture",
            {"req_id": "R-1", "capture": {"explore_time": 5}},
        ),
        id="raman",
    ),
    pytest.param(
        _target(
            DEVICES_DIR / "nmr",
            "start_task",
            {"batch_id": 1001},
        ),
        id="nmr",
    ),
    pytest.param(
        _target(
            DEVICES_DIR / "pi",
            "power_on",
            {},
        ),
        id="pi",
    ),
    pytest.param(
        _target(
            DEVICES_DIR / "gpc",
            "upload_task_data",
            {"task_data": [{"sample": "S-1"}]},
        ),
        id="gpc",
    ),
    pytest.param(
        _target(
            DEVICES_DIR / "ir",
            "check_status",
            {},
        ),
        id="ir",
    ),
    pytest.param(
        _target(
            DEVICES_DIR / "lcms",
            "check_status",
            {},
        ),
        id="lcms",
    ),
    pytest.param(
        _target(
            DEVICES_DIR / "resin",
            "trigger_generate",
            {"experiment_plan": "示例实验方案"},
        ),
        id="resin",
    ),
    pytest.param(
        _target(
            DEVICES_DIR / "metal_108",
            "check_status",
            {},
        ),
        id="metal_108",
    ),
    pytest.param(
        _target(
            DEVICES_DIR / "cat_108",
            "check_status",
            {},
        ),
        id="cat_108",
    ),
    pytest.param(
        _target(
            DEVICES_DIR / "micro_108",
            "check_status",
            {},
        ),
        id="micro_108",
    ),
]


@pytest.fixture(params=TARGETS)
def conformance(request, tmp_path):
    """按参数装配一个模拟模式的设备路由测试应用。"""
    (
        package_dir,
        instance_extra,
        task_type,
        params,
        long_task,
        failing_task,
        files_task,
    ) = request.param
    load_package(Path(package_dir))
    devices_dir = tmp_path / "devices"
    shutil.copytree(package_dir, devices_dir / "pkg")
    app = build_app(
        tmp_path,
        {"device-under-test": {"package": "pkg", "sim": True, **instance_extra}},
        devices_dir=devices_dir,
    )
    yield SimpleNamespace(
        client=TestClient(app),
        prefix="/devices/device-under-test/api/v1",
        task_type=task_type,
        params=params,
        long_task=long_task,
        failing_task=failing_task,
        files_task=files_task,
    )
    app.state.manager.shutdown(wait_seconds=0)
    app.state.store.close()


def _create(conformance, **extra):
    """按目标登记的任务类型下发一个任务，返回响应。"""
    payload = {
        "task_type": conformance.task_type,
        "params": conformance.params,
        "auto_start": True,
        **extra,
    }
    return conformance.client.post(f"{conformance.prefix}/tasks", json=payload)


def _wait_terminal(conformance, task_id: str) -> dict:
    """轮询到任务进入终态。"""
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        response = conformance.client.get(f"{conformance.prefix}/tasks/{task_id}")
        task = response.json()["data"]
        if task["status"] in TERMINAL:
            return task
        time.sleep(0.02)
    raise AssertionError("等待任务进入终态超时")


def _required_params(conformance) -> list[str]:
    """从设备信息里读出目标任务的必填参数。"""
    info = conformance.client.get(f"{conformance.prefix}/device/info").json()["data"]
    spec = next(
        item for item in info["task_types"] if item["task_type"] == conformance.task_type
    )
    return list(spec["params_schema"].get("required") or [])


def test_device_info_is_complete(conformance) -> None:
    """设备信息带齐标准 4.1 节的字段，能力声明里只有网关实现的那四个。"""
    response = conformance.client.get(f"{conformance.prefix}/device/info")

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
    response = conformance.client.get(f"{conformance.prefix}/device/status")

    assert time.monotonic() - started < 1
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["status"] in DEVICE_STATES
    assert data["device_id"] == "device-under-test"
    assert "current_task_id" in data
    assert data["updated_at"]


def test_create_task_returns_task_and_rejects_bad_params(conformance) -> None:
    """合法下发返回任务对象；参数不合法返回 40001 且说明可读。"""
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

    required = _required_params(conformance)
    if required:
        broken = conformance.client.post(
            f"{conformance.prefix}/tasks",
            json={"task_type": conformance.task_type, "params": {}},
        )
        assert broken.status_code == 400
        assert broken.json()["code"] == 40001
        expected = "任务参数不合法：缺少必填参数 " + ", ".join(required)
        assert broken.json()["message"] == expected
    else:
        broken = conformance.client.post(
            f"{conformance.prefix}/tasks",
            json={"task_type": conformance.task_type, "params": "invalid"},
        )
        assert broken.status_code == 400
        assert broken.json()["code"] == 40001

    unknown = conformance.client.post(
        f"{conformance.prefix}/tasks",
        json={"task_type": "no-such-type", "params": {}},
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
        f"{conformance.prefix}/tasks", params={"task_type": conformance.task_type}
    ).json()["data"]
    assert listed["total"] == 1


def test_task_completes_and_results_follow_contract(conformance) -> None:
    """自动启动的任务进入终态；结果接口的结构符合标准 4.6 节。"""
    task_id = _create(conformance).json()["data"]["task_id"]

    task = _wait_terminal(conformance, task_id)
    assert task["status"] == "COMPLETED"
    assert task["result_ready"] is True
    assert task["progress"] == 100

    results = conformance.client.get(f"{conformance.prefix}/tasks/{task_id}/results")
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
    stopped = conformance.client.post(f"{conformance.prefix}/tasks/{task_id}/stop")
    assert time.monotonic() - started < 3
    assert stopped.status_code == 200
    task = _wait_terminal(conformance, task_id)
    assert task["status"] == "CANCELED"
    assert task["error"] and task["error"]["message"]

    restart = conformance.client.post(f"{conformance.prefix}/tasks/{task_id}/start")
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
    response = getattr(conformance.client, method)(f"{conformance.prefix}{path}")

    assert response.status_code == status
    body = response.json()
    assert ENVELOPE_KEYS <= set(body)
    assert body["code"] == code
    assert body["timestamp"]


def test_file_endpoints_exist(conformance) -> None:
    """文件列表接口存在，返回标准 2.6 节的分页结构。"""
    task_id = _create(conformance).json()["data"]["task_id"]
    _wait_terminal(conformance, task_id)

    response = conformance.client.get(f"{conformance.prefix}/tasks/{task_id}/files")

    assert response.status_code == 200
    data = response.json()["data"]
    assert {"items", "page", "page_size", "total"} <= set(data)
    for item in data["items"]:
        for field in ("file_id", "name", "format", "size", "created_at"):
            assert field in item


def test_devices_list_matches_device_info(conformance) -> None:
    """设备清单里的条目与设备自己的信息接口一致，入口路径可用。"""
    response = conformance.client.get("/api/v1/devices")

    assert response.status_code == 200
    items = response.json()["data"]["items"]
    assert [item["device_id"] for item in items] == ["device-under-test"]
    entry = items[0]
    assert entry["base_path"] == "/devices/device-under-test"
    assert entry["vendor"] and entry["category"] and entry["device_type"]
    info = conformance.client.get(f"{conformance.prefix}/device/info").json()["data"]
    assert entry["info"] == info


def test_created_task_waits_for_start(conformance) -> None:
    """不自动启动的任务停在 CREATED，结果未就绪，启动后执行到完成。"""
    task_id = _create(conformance, auto_start=False).json()["data"]["task_id"]

    task = conformance.client.get(f"{conformance.prefix}/tasks/{task_id}").json()["data"]
    assert task["status"] == "CREATED"
    not_ready = conformance.client.get(f"{conformance.prefix}/tasks/{task_id}/results")
    assert not_ready.status_code == 409
    assert not_ready.json()["code"] == 40901

    started = conformance.client.post(f"{conformance.prefix}/tasks/{task_id}/start")
    assert started.status_code == 200
    assert started.json()["data"]["status"] == "RUNNING"
    assert _wait_terminal(conformance, task_id)["status"] == "COMPLETED"


def test_failed_task_carries_error(conformance) -> None:
    """失败的任务带着设备侧的错误码与说明，结果接口能返回它的状态。"""
    if conformance.failing_task is None:
        pytest.skip("这个设备包没有必然失败的任务类型")
    task_type, params = conformance.failing_task
    payload = {"task_type": task_type, "params": params, "auto_start": True}
    task_id = conformance.client.post(
        f"{conformance.prefix}/tasks", json=payload
    ).json()["data"]["task_id"]

    task = _wait_terminal(conformance, task_id)

    assert task["status"] == "FAILED"
    assert task["error"]["code"]
    assert task["error"]["message"]
    assert task["result_ready"] is True
    results = conformance.client.get(f"{conformance.prefix}/tasks/{task_id}/results")
    assert results.status_code == 200
    assert results.json()["data"]["status"] == "FAILED"


def test_auto_start_enters_running_and_stop_answers_within_3s(conformance) -> None:
    """自动启动的任务进入 RUNNING，设备显示 BUSY；停止执行中的任务 3 秒内响应，任务转为 CANCELED。"""
    if conformance.long_task is None:
        pytest.skip("这个设备包没有耗时任务类型")
    task_type, params = conformance.long_task
    payload = {"task_type": task_type, "params": params, "auto_start": True}
    created = conformance.client.post(
        f"{conformance.prefix}/tasks", json=payload
    ).json()["data"]
    assert created["status"] == "RUNNING"
    device_status = conformance.client.get(
        f"{conformance.prefix}/device/status"
    ).json()["data"]
    assert device_status["status"] == "BUSY"
    assert device_status["current_task_id"] == created["task_id"]

    started = time.monotonic()
    stopped = conformance.client.post(
        f"{conformance.prefix}/tasks/{created['task_id']}/stop"
    )

    assert time.monotonic() - started < 3
    assert stopped.status_code == 200
    assert _wait_terminal(conformance, created["task_id"])["status"] == "CANCELED"


def test_result_files_can_be_downloaded(conformance) -> None:
    """结果文件逐个可下载：内容非空、长度与清单一致，中文文件名也能正常返回。"""
    if conformance.files_task is None:
        pytest.skip("这个设备包没有结果文件")
    task_type, params = conformance.files_task
    payload = {"task_type": task_type, "params": params, "auto_start": True}
    task_id = conformance.client.post(
        f"{conformance.prefix}/tasks", json=payload
    ).json()["data"]["task_id"]
    _wait_terminal(conformance, task_id)
    files = conformance.client.get(
        f"{conformance.prefix}/tasks/{task_id}/files"
    ).json()["data"]["items"]
    assert files

    for item in files:
        download = conformance.client.get(
            f"{conformance.prefix}/tasks/{task_id}/files/{item['file_id']}/download",
        )
        assert download.status_code == 200
        assert download.content
        assert len(download.content) == item["size"]
        assert len(download.headers.get_list("content-length")) == 1
        disposition = download.headers["content-disposition"]
        if item["name"].isascii():
            assert f'filename="{item["name"]}"' in disposition
        else:
            assert "filename*=UTF-8''" in disposition
            assert quote(item["name"]) in disposition

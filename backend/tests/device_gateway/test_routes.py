"""每台设备的标准接口路由测试。"""

import time
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from app.device_gateway.errors import DeviceError, DeviceUnreachable
from tests.device_gateway.support import build_app

PREFIX = "/devices/demo-01/api/v1"
TERMINAL = ("COMPLETED", "FAILED", "CANCELED")


def _create(client, task_type: str, params: dict | None = None, **extra) -> dict:
    """下发一个自动启动的任务，返回任务对象。"""
    response = client.post(
        f"{PREFIX}/tasks",
        json={"task_type": task_type, "params": params or {}, "auto_start": True, **extra},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def _wait_terminal(client, task_id: str) -> dict:
    """轮询到任务进入终态。"""
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        task = client.get(f"{PREFIX}/tasks/{task_id}").json()["data"]
        if task["status"] in TERMINAL:
            return task
        time.sleep(0.02)
    raise AssertionError("等待任务进入终态超时")


def test_device_info_follows_envelope(gateway) -> None:
    """设备信息接口返回标准包络，带能力声明与任务类型清单。"""
    response = gateway.client.get(f"{PREFIX}/device/info")

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 0
    assert body["data"]["device_id"] == "demo-01"
    assert body["data"]["api_version"] == "1.0"
    assert body["data"]["capabilities"] == [
        "task.create",
        "task.stop",
        "task.start",
        "task.list",
    ]
    assert [item["task_type"] for item in body["data"]["task_types"]] == [
        "export_report",
        "fail",
        "long_run",
        "measure",
    ]


def test_device_status_is_idle_then_busy(gateway) -> None:
    """没有任务时状态是 IDLE；有任务在执行时是 BUSY 并带当前任务 ID。"""
    idle = gateway.client.get(f"{PREFIX}/device/status").json()["data"]

    assert idle["status"] == "IDLE"
    assert idle["current_task_id"] is None
    assert idle["device_id"] == "demo-01"
    assert idle["error"] is None
    assert idle["updated_at"]

    running = _create(gateway.client, "long_run", {"seconds": 1})

    busy = gateway.client.get(f"{PREFIX}/device/status").json()["data"]
    assert busy["status"] == "BUSY"
    assert busy["current_task_id"] == running["task_id"]


def test_short_task_lifecycle_over_http(gateway) -> None:
    """下发、查询、取结果、列文件、下载文件，一次走通。"""
    created = _create(gateway.client, "measure", {"sample": "S-001"})

    final = _wait_terminal(gateway.client, created["task_id"])
    assert final["status"] == "COMPLETED"
    assert final["result_ready"] is True
    assert final["params"] == {"sample": "S-001"}

    results = gateway.client.get(f"{PREFIX}/tasks/{created['task_id']}/results").json()["data"]
    assert results["status"] == "COMPLETED"
    assert results["data"]["sample"] == "S-001"
    assert results["file_ids"] == ["F-0001"]

    files = gateway.client.get(f"{PREFIX}/tasks/{created['task_id']}/files").json()["data"]
    assert files["total"] == 1
    assert files["items"][0]["name"] == f"{created['task_id']}-result.csv"

    download = gateway.client.get(
        f"{PREFIX}/tasks/{created['task_id']}/files/F-0001/download"
    )
    assert download.status_code == 200
    assert download.content == f"task,{created['task_id']}\nstatus,COMPLETED\n".encode("utf-8")
    assert download.headers["content-type"].startswith("text/csv")
    assert download.headers["content-disposition"] == (
        f'attachment; filename="{created["task_id"]}-result.csv"'
    )


def test_download_unknown_file_returns_40401(gateway) -> None:
    """文件不存在时返回 40401。"""
    created = _create(gateway.client, "measure", {"sample": "S-002"})
    _wait_terminal(gateway.client, created["task_id"])

    response = gateway.client.get(f"{PREFIX}/tasks/{created['task_id']}/files/F-9999/download")

    assert response.status_code == 404
    assert response.json()["code"] == 40401


def test_download_unreachable_returns_50001(gateway, monkeypatch) -> None:
    """下载文件时设备接口不可达，返回 50001 的标准包络。"""

    def unreachable(task: dict, file_id: str) -> tuple[bytes, str]:
        """模拟下载时设备接口不可达。"""
        raise DeviceUnreachable("设备接口不可达：127.0.0.1:7001")

    monkeypatch.setattr(gateway.device, "read_file", unreachable)
    created = _create(gateway.client, "measure", {"sample": "S-008"})
    _wait_terminal(gateway.client, created["task_id"])

    response = gateway.client.get(
        f"{PREFIX}/tasks/{created['task_id']}/files/F-0001/download"
    )

    assert response.status_code == 500
    body = response.json()
    assert body["code"] == 50001
    assert body["message"] == "设备接口不可达：127.0.0.1:7001"


def test_download_filename_with_chinese_characters(gateway, monkeypatch) -> None:
    """中文文件名的下载正常：内容正确，Content-Disposition 按 RFC 5987 编码。"""

    def list_files(task: dict) -> list[dict]:
        """返回中文文件名的文件清单。"""
        return [
            {
                "file_id": "F-0001",
                "name": f"{task['task_id']}-测量结果.csv",
                "format": "csv",
                "size": 32,
                "category": "report",
                "checksum": None,
                "created_at": task.get("ended_at") or "",
            }
        ]

    def read_file(task: dict, file_id: str) -> tuple[bytes, str]:
        """返回固定的文件内容。"""
        return "任务,结果\n".encode("utf-8"), "text/csv"

    monkeypatch.setattr(gateway.device, "list_files", list_files)
    monkeypatch.setattr(gateway.device, "read_file", read_file)
    created = _create(gateway.client, "measure", {"sample": "S-009"})
    _wait_terminal(gateway.client, created["task_id"])

    filename = f"{created['task_id']}-测量结果.csv"
    content = "任务,结果\n".encode("utf-8")
    response = gateway.client.get(
        f"{PREFIX}/tasks/{created['task_id']}/files/F-0001/download"
    )

    assert response.status_code == 200
    assert response.content == content
    assert response.headers["content-disposition"] == (
        f"attachment; filename=\"download\"; filename*=UTF-8''{quote(filename)}"
    )
    assert response.headers.get_list("content-length") == [str(len(content))]


def test_results_before_ready_returns_40901(gateway) -> None:
    """任务还没结束时取结果返回 40901。"""
    created = _create(gateway.client, "long_run", {"seconds": 1})

    response = gateway.client.get(f"{PREFIX}/tasks/{created['task_id']}/results")

    assert response.status_code == 409
    assert response.json()["code"] == 40901


def test_unknown_task_returns_40401(gateway) -> None:
    """查不存在的任务返回 40401。"""
    response = gateway.client.get(f"{PREFIX}/tasks/T-NOPE0000000")

    assert response.status_code == 404
    assert response.json()["code"] == 40401


def test_stop_created_task_and_stop_again(gateway) -> None:
    """停止还没启动的任务立即变成 CANCELED；再停止返回 40901。"""
    created = _create(gateway.client, "measure", {"sample": "S-003"}, auto_start=False)

    stopped = gateway.client.post(f"{PREFIX}/tasks/{created['task_id']}/stop")

    assert stopped.status_code == 200
    assert stopped.json()["data"]["status"] == "CANCELED"
    again = gateway.client.post(f"{PREFIX}/tasks/{created['task_id']}/stop")
    assert again.status_code == 409
    assert again.json()["code"] == 40901


def test_start_created_task(gateway) -> None:
    """不自动启动的任务停在 CREATED，调用启动接口后执行到完成。"""
    created = _create(gateway.client, "measure", {"sample": "S-004"}, auto_start=False)

    started = gateway.client.post(f"{PREFIX}/tasks/{created['task_id']}/start")

    assert started.status_code == 200
    assert started.json()["data"]["status"] == "RUNNING"
    assert _wait_terminal(gateway.client, created["task_id"])["status"] == "COMPLETED"


@pytest.mark.parametrize(
    "method, path",
    [
        ("post", "/tasks/{task_id}/pause"),
        ("post", "/tasks/{task_id}/resume"),
        ("delete", "/tasks/{task_id}"),
        ("get", "/methods"),
    ],
)
def test_unsupported_actions_return_41001(gateway, method: str, path: str) -> None:
    """没实现的标准动作被调用时返回 41001。"""
    created = _create(gateway.client, "measure", {"sample": "S-005"}, auto_start=False)

    response = getattr(gateway.client, method)(
        f"{PREFIX}{path.format(task_id=created['task_id'])}"
    )

    assert response.status_code == 405
    assert response.json()["code"] == 41001


def test_task_list_filters_and_paginates(gateway) -> None:
    """任务列表可过滤、分页，响应是标准包络里的分页结构。"""
    for index in range(3):
        created = _create(gateway.client, "measure", {"sample": f"S-01{index}"})
        _wait_terminal(gateway.client, created["task_id"])

    page = gateway.client.get(
        f"{PREFIX}/tasks", params={"page": 1, "page_size": 2}
    ).json()["data"]
    assert page["total"] == 3
    assert len(page["items"]) == 2
    assert page["page"] == 1
    assert page["page_size"] == 2
    assert "result" not in page["items"][0]

    filtered = gateway.client.get(
        f"{PREFIX}/tasks", params={"status": "FAILED"}
    ).json()["data"]
    assert filtered["total"] == 0

    too_big = gateway.client.get(f"{PREFIX}/tasks", params={"page_size": 101})
    assert too_big.status_code == 400
    assert too_big.json()["code"] == 40001


def test_invalid_params_return_40001_in_envelope(gateway) -> None:
    """任务参数不符合定义时返回 40001，说明是中文。"""
    response = gateway.client.post(
        f"{PREFIX}/tasks", json={"task_type": "measure", "params": {}}
    )

    assert response.status_code == 400
    body = response.json()
    assert body["code"] == 40001
    assert body["message"] == "任务参数不合法：缺少必填参数 sample"
    assert body["data"] is None


def test_malformed_body_returns_40001(gateway) -> None:
    """请求体不是对象时返回 40001 的标准包络，而不是框架默认的 422。"""
    response = gateway.client.post(f"{PREFIX}/tasks", json="not-an-object")

    assert response.status_code == 400
    assert response.json()["code"] == 40001


def test_busy_device_returns_41002(gateway) -> None:
    """设备有任务在执行时，再下发任务返回 41002。"""
    _create(gateway.client, "long_run", {"seconds": 1})

    response = gateway.client.post(
        f"{PREFIX}/tasks",
        json={"task_type": "measure", "params": {"sample": "S-006"}, "auto_start": True},
    )

    assert response.status_code == 409
    assert response.json()["code"] == 41002


def test_stopping_running_task_returns_quickly(gateway) -> None:
    """停止执行中的任务：接口很快返回，任务最终是 CANCELED。"""
    created = _create(gateway.client, "long_run", {"seconds": 5})

    started = time.monotonic()
    response = gateway.client.post(f"{PREFIX}/tasks/{created['task_id']}/stop")

    assert time.monotonic() - started < 3
    assert response.status_code == 200
    assert _wait_terminal(gateway.client, created["task_id"])["status"] == "CANCELED"


def test_status_unreachable_returns_50001(gateway, monkeypatch) -> None:
    """设备接口不可达时，状态接口返回 50001。"""

    def unreachable() -> dict:
        """模拟设备接口不可达。"""
        raise DeviceUnreachable("设备接口不可达：127.0.0.1:7001")

    monkeypatch.setattr(gateway.device, "get_status", unreachable)

    response = gateway.client.get(f"{PREFIX}/device/status")

    assert response.status_code == 500
    body = response.json()
    assert body["code"] == 50001
    assert body["message"] == "设备接口不可达：127.0.0.1:7001"


def test_status_device_error_returns_42001(gateway, monkeypatch) -> None:
    """设备侧业务错误返回 42001。"""

    def broken() -> dict:
        """模拟设备异常。"""
        raise DeviceError("探头温度超限")

    monkeypatch.setattr(gateway.device, "get_status", broken)

    response = gateway.client.get(f"{PREFIX}/device/status")

    assert response.status_code == 422
    assert response.json()["code"] == 42001
    assert response.json()["message"] == "探头温度超限"


def test_status_unexpected_error_maps_to_50001_without_breaking_others(tmp_path, monkeypatch) -> None:
    """设备包读状态时抛了未预期的异常：状态接口返回 50001，本设备其它接口与别的设备照常。"""
    app = build_app(
        tmp_path,
        {"demo-01": {"package": "demo"}, "demo-02": {"package": "demo"}},
    )
    client = TestClient(app)

    def exploded() -> dict:
        """模拟设备包里的未预期异常。"""
        raise RuntimeError("设备包内部出错")

    monkeypatch.setattr(app.state.loaded_devices[0].device, "get_status", exploded)

    status = client.get("/devices/demo-01/api/v1/device/status")
    assert status.status_code == 500
    assert status.json()["code"] == 50001

    # 同一台设备的其它接口照常
    assert client.get("/devices/demo-01/api/v1/device/info").status_code == 200
    created = client.post(
        "/devices/demo-01/api/v1/tasks",
        json={"task_type": "measure", "params": {"sample": "S-007"}, "auto_start": True},
    ).json()["data"]
    # 别的设备照常
    assert client.get("/devices/demo-02/api/v1/device/status").json()["data"]["status"] == "IDLE"
    deadline = time.monotonic() + 5
    final = None
    while time.monotonic() < deadline:
        final = client.get(f"/devices/demo-01/api/v1/tasks/{created['task_id']}").json()["data"]
        if final["status"] == "COMPLETED":
            break
        time.sleep(0.02)
    assert final["status"] == "COMPLETED"
    app.state.manager.shutdown(wait_seconds=0)


def test_results_maps_list_files_device_error_and_unreachable(gateway, monkeypatch) -> None:
    """列文件抛 DeviceError 返回 42001 原文；抛 DeviceUnreachable 返回 50001 原文。"""
    created = _create(gateway.client, "measure", {"sample": "S-A4-HTTP"})
    _wait_terminal(gateway.client, created["task_id"])

    def fail_device(task: dict) -> list[dict]:
        """模拟设备侧业务错误。

        Args:
            task: 任务对象。
        """
        raise DeviceError("结果目录权限不足")

    monkeypatch.setattr(gateway.device, "list_files", fail_device)
    err_resp = gateway.client.get(f"{PREFIX}/tasks/{created['task_id']}/results")
    assert err_resp.status_code == 422
    assert err_resp.json()["code"] == 42001
    assert err_resp.json()["message"] == "结果目录权限不足"

    def fail_unreachable(task: dict) -> list[dict]:
        """模拟设备不可达。

        Args:
            task: 任务对象。
        """
        raise DeviceUnreachable("结果接口连接超时")

    monkeypatch.setattr(gateway.device, "list_files", fail_unreachable)
    down_resp = gateway.client.get(f"{PREFIX}/tasks/{created['task_id']}/results")
    assert down_resp.status_code == 500
    assert down_resp.json()["code"] == 50001
    assert down_resp.json()["message"] == "结果接口连接超时"


def test_download_sanitizes_quotes_and_newlines_and_fallbacks_missing_name(
    gateway, monkeypatch
) -> None:
    """文件名含引号和换行时下载返回 200 且头里不含引号或换行；缺 name 用 file_id 兜底。"""
    monkeypatch.setattr(
        gateway.device,
        "list_files",
        lambda task: [
            {"file_id": "F-DIRTY", "name": 'bad"name\r\n.csv'},
            {"file_id": "F-NONAME"},
        ],
    )
    monkeypatch.setattr(
        gateway.device,
        "read_file",
        lambda task, file_id: (b"ok\n", "text/csv"),
    )
    created = _create(gateway.client, "measure", {"sample": "S-A4-DL"})
    _wait_terminal(gateway.client, created["task_id"])

    dirty = gateway.client.get(f"{PREFIX}/tasks/{created['task_id']}/files/F-DIRTY/download")
    assert dirty.status_code == 200
    disposition = dirty.headers["content-disposition"]
    assert "\r" not in disposition and "\n" not in disposition
    assert disposition == 'attachment; filename="bad\'name  .csv"'

    fallback = gateway.client.get(f"{PREFIX}/tasks/{created['task_id']}/files/F-NONAME/download")
    assert fallback.status_code == 200
    assert fallback.headers["content-disposition"] == 'attachment; filename="F-NONAME"'


def test_device_info_unexpected_error_returns_50001(gateway, monkeypatch) -> None:
    """设备的 get_info 抛未预期异常时，info 接口返回 500 与 50001 包络。"""

    def broken() -> dict:
        """模拟读取设备信息抛未预期异常。"""
        raise RuntimeError("硬件信息损坏")

    monkeypatch.setattr(gateway.device, "get_info", broken)

    response = gateway.client.get(f"{PREFIX}/device/info")

    assert response.status_code == 500
    body = response.json()
    assert body["code"] == 50001
    assert body["data"] is None


def test_device_status_non_mapping_returns_50001(gateway, monkeypatch) -> None:
    """设备的 get_status 返回不可转字典的对象时，状态接口返回 500 与 50001 包络。"""
    monkeypatch.setattr(gateway.device, "get_status", lambda: 12345)

    response = gateway.client.get(f"{PREFIX}/device/status")

    assert response.status_code == 500
    body = response.json()
    assert body["code"] == 50001
    assert body["data"] is None

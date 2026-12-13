"""Raman 设备包测试：用假的厂商 HTTP 服务验证请求与返回的映射。"""

import time
from pathlib import Path

import pytest

from app.device_gateway.device_base import DeviceInstance
from app.device_gateway.errors import DeviceUnreachable
from app.device_gateway.loader import load_package
from app.device_gateway.store import TaskStore
from app.device_gateway.tasks import TaskManager
from tests.device_gateway.support import FakeVendorServer

from app.device_gateway.loader import DEFAULT_DEVICES_DIR
PACKAGE_DIR = DEFAULT_DEVICES_DIR / "raman"
TERMINAL = ("COMPLETED", "FAILED", "CANCELED")


@pytest.fixture
def vendor():
    """起一个假的 Raman 厂商服务，用完关掉。"""
    server = FakeVendorServer()
    server.start()
    yield server
    server.stop()


def _device(capture_base_url: str, result_base_url: str, *, sim: bool = False):
    """构造一台 Raman 设备。

    Args:
        capture_base_url: 采集与对焦接口的基础地址。
        result_base_url: 结果查询接口的基础地址。
        sim: 是否用模拟实现。
    """
    spec = load_package(PACKAGE_DIR)
    instance = DeviceInstance(
        device_id="raman_2278",
        package="raman",
        sim=sim,
        timeout_seconds=5.0,
        endpoints={
            "capture_base_url": capture_base_url,
            "result_base_url": result_base_url,
        },
    )
    return spec.device_class(instance, spec.profile)


def _run(device, task_type: str, params: dict) -> tuple[dict, dict | None]:
    """执行一个任务到终态。

    Args:
        device: 设备。
        task_type: 任务类型。
        params: 任务参数。

    Returns:
        （任务对象，任务结果）；任务没有结果时第二项为 None。
    """
    manager = TaskManager(TaskStore(":memory:"))
    try:
        created = manager.create_task(
            device, {"task_type": task_type, "params": params, "auto_start": True}
        )
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            task = manager.get_task(device, created["task_id"])
            if task["status"] in TERMINAL:
                results = (
                    manager.get_results(device, task["task_id"])
                    if task["result_ready"]
                    else None
                )
                return task, results
            time.sleep(0.02)
        raise AssertionError("等待任务进入终态超时")
    finally:
        manager.shutdown()


def _closed_port() -> int:
    """起一个服务再关掉，拿到一个确定没人监听的端口。"""
    server = FakeVendorServer()
    server.start()
    port = server.port
    server.stop()
    return port


def test_device_info_lists_the_three_actions(vendor) -> None:
    """设备信息声明三种任务类型，类型与分类沿用迁移前的。"""
    device = _device(vendor.base_url, vendor.base_url)

    info = device.get_info()

    assert info["device_id"] == "raman_2278"
    assert info["vendor"] == "raman"
    assert info["model"] == "Raman"
    assert info["description"] == "拉曼光谱仪"
    assert [(item["task_type"], item["name"]) for item in info["task_types"]] == [
        ("camera_focus", "镜头对焦"),
        ("capture", "采集"),
        ("get_result", "查询任务结果"),
    ]
    capture = next(item for item in info["task_types"] if item["task_type"] == "capture")
    assert capture["params_schema"]["required"] == ["req_id", "capture"]


def test_capture_posts_request_id_and_body(vendor) -> None:
    """采集任务把 req_id 与 capture 原样 POST 给厂商，厂商响应原样作为结果。"""
    vendor.routes[("POST", "/raman/jy/capture")] = {
        "json": {"code": 0, "msg": "success", "req_id": "R-1"}
    }
    device = _device(vendor.base_url, vendor.base_url)

    task, results = _run(
        device, "capture", {"req_id": "R-1", "capture": {"explore_time": 5, "laser": 20}}
    )

    assert task["status"] == "COMPLETED"
    assert vendor.requests == [
        {
            "method": "POST",
            "path": "/raman/jy/capture",
            "query": {},
            "json": {"req_id": "R-1", "capture": {"explore_time": 5, "laser": 20}},
        }
    ]
    assert results["data"] == {"code": 0, "msg": "success", "req_id": "R-1"}


def test_camera_focus_posts_params_with_method_zero(vendor) -> None:
    """镜头对焦把三个参数连同固定的 method: 0 一起 POST 给厂商。"""
    vendor.routes[("POST", "/raman/jy/camera")] = {"json": {"code": 0, "msg": "focus ok"}}
    device = _device(vendor.base_url, vendor.base_url)

    task, results = _run(device, "camera_focus", {"rt": 8000, "rb": 5000, "s": 3})

    assert task["status"] == "COMPLETED"
    assert vendor.requests[0]["json"] == {"rt": 8000, "rb": 5000, "s": 3, "method": 0}
    assert results["data"] == {"code": 0, "msg": "focus ok"}


def test_get_result_queries_by_request_id(vendor) -> None:
    """查询结果按请求编号发 GET。"""
    vendor.routes[("GET", "/raman/jy/result")] = {
        "json": {"code": 0, "msg": "success", "data": {"status": "finished"}}
    }
    device = _device(vendor.base_url, vendor.base_url)

    task, results = _run(device, "get_result", {"req_id": "R-9"})

    assert task["status"] == "COMPLETED"
    assert vendor.requests[0]["method"] == "GET"
    assert vendor.requests[0]["path"] == "/raman/jy/result"
    assert vendor.requests[0]["query"] == {"req_id": ["R-9"]}
    assert results["data"]["data"] == {"status": "finished"}


def test_vendor_http_error_fails_the_task(vendor) -> None:
    """厂商接口返回 HTTP 错误时任务失败，原因里带上状态码与路径。"""
    vendor.routes[("POST", "/raman/jy/capture")] = {"status": 500, "json": {"msg": "内部错误"}}
    device = _device(vendor.base_url, vendor.base_url)

    task, results = _run(device, "capture", {"req_id": "R-2", "capture": {}})

    assert task["status"] == "FAILED"
    assert task["error"] == {
        "code": "E-DEVICE-01",
        "message": "设备接口返回错误：HTTP 500（/raman/jy/capture）",
    }
    assert results["status"] == "FAILED"
    assert results["data"] == {}


def test_unreachable_vendor_fails_the_task_as_unreachable(vendor) -> None:
    """厂商接口连不上时任务失败，错误码是 E-UNREACHABLE。"""
    closed = f"http://127.0.0.1:{_closed_port()}"
    device = _device(closed, closed)

    task, _ = _run(device, "capture", {"req_id": "R-3", "capture": {}})

    assert task["status"] == "FAILED"
    assert task["error"]["code"] == "E-UNREACHABLE"
    assert "设备接口不可达" in task["error"]["message"]


def test_non_json_response_is_returned_as_raw_text(vendor) -> None:
    """厂商返回的不是 JSON 时，结果里放原始文本，与迁移前一致。"""
    vendor.routes[("POST", "/raman/jy/capture")] = {"status": 200, "text": "accepted R-4"}
    device = _device(vendor.base_url, vendor.base_url)

    task, results = _run(device, "capture", {"req_id": "R-4", "capture": {}})

    assert task["status"] == "COMPLETED"
    assert results["data"] == {"raw_text": "accepted R-4"}


def test_status_is_idle_when_any_endpoint_reachable(vendor) -> None:
    """任一接口地址可达就算在线；都不可达时抛不可达，并且 1.5 秒内返回。"""
    closed = f"http://127.0.0.1:{_closed_port()}"

    assert _device(vendor.base_url, closed).get_status()["status"] == "IDLE"
    assert _device(closed, vendor.base_url).get_status()["status"] == "IDLE"

    started = time.monotonic()
    with pytest.raises(DeviceUnreachable):
        _device(closed, closed).get_status()
    assert time.monotonic() - started < 1.5


def test_simulator_finishes_tasks_without_vendor() -> None:
    """模拟模式下三个任务都成功，不需要任何厂商服务。"""
    device = _device("", "", sim=True)

    assert device.get_status()["status"] == "IDLE"
    cases = (
        ("capture", {"req_id": "R-5", "capture": {"laser": 20}}),
        ("camera_focus", {"rt": 8000, "rb": 5000, "s": 3}),
        ("get_result", {"req_id": "R-5"}),
    )
    for task_type, params in cases:
        task, results = _run(device, task_type, params)
        assert task["status"] == "COMPLETED", task_type
        assert results["data"]["data"]["sim"] is True


def test_missing_endpoint_is_rejected_unless_simulating() -> None:
    """不是模拟模式却缺少接口地址时，构造设备就报错，加载器会跳过这台设备。"""
    with pytest.raises(ValueError, match="缺少 endpoints.capture_base_url"):
        _device("", "")

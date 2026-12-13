"""内置设备网关融合端到端测试：零 HTTP 环回直接注册、探测状态、读取目录并执行任务。"""

import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.adapters.standard_api_client import StandardApiError
from app.adapters.standard_api_config import build_standard_client
from app.core.config import DeviceItemSettings, get_settings
from app.device_gateway.local_client import InProcessGatewayClient
from app.device_gateway.runtime import EmbeddedDeviceGateway, RetentionRunner
from app.device_gateway.store import TaskStore
from app.device_gateway.tasks import TaskManager
from app.devices.registry import get_device
from app.services.device_service import DeviceService
from main import app
from tests.device_gateway.support import write_config


def test_embedded_gateway_runs_raman_end_to_end_in_process(tmp_path: Path) -> None:
    """内置网关加载模拟 Raman 后，平台单进程即可刷新状态、查画布目录并执行任务。"""
    device_id = "raman_inprocess_e2e"
    config_file = write_config(
        tmp_path / "gateway.yaml",
        {
            device_id: {
                "package": "raman",
                "name": "拉曼光谱仪",
                "location": "A-118",
                "display_order": 4,
                "sim": True,
                "status_timeout_seconds": 2,
            }
        },
    )
    gw = EmbeddedDeviceGateway()
    gw.load(config_file)
    try:
        std_client = build_standard_client(device_id)
        assert isinstance(std_client, InProcessGatewayClient)

        client = TestClient(app)
        entry = next(
            item for item in client.get("/api/devices").json()["items"] if item["key"] == device_id
        )
        assert entry["adapter_type"] == "standard_api"
        assert entry["image_url"] == "/api/device-images/RamanSpectrometer"

        refreshed = client.post(f"/api/devices/{device_id}/refresh-status")
        assert refreshed.status_code == 200, refreshed.text
        assert refreshed.json()["status_snapshot"]["state"] == "online"

        catalog = client.get(f"/api/devices/{device_id}/catalog").json()
        assert [item["task_type"] for item in catalog["task_types"]] == [
            "camera_focus",
            "capture",
            "get_result",
        ]

        response = client.post(
            f"/api/devices/{device_id}/tasks/run",
            json={"task_type": "camera_focus", "params": {"rt": 8000, "rb": 5000, "s": 3}},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["status"] == "COMPLETED"
        assert body["task_id"].startswith("T-")
        assert body["result"]["data"]["focused"] is True
        assert body["result"]["code"] == 0
    finally:
        gw.shutdown(wait_seconds=0)

    assert get_device(device_id) is None


def test_embedded_gateway_keeps_local_image_and_enabled_overrides_and_sorts(
    tmp_path: Path,
) -> None:
    """内置网关保留运维本地配置的 image/enabled，并按 display_order 排序。"""
    get_settings().devices.items["gw_order_b"] = DeviceItemSettings(
        enabled=False, image="custom.png"
    )
    config_file = write_config(
        tmp_path / "gateway.yaml",
        {
            "gw_order_b": {
                "package": "pi",
                "display_order": 5,
                "sim": True,
                "status_timeout_seconds": 3,
            },
            "gw_order_a": {
                "package": "nmr",
                "display_order": 1,
                "sim": True,
            },
        },
    )
    gw = EmbeddedDeviceGateway()
    gw.load(config_file)
    try:
        item = get_settings().devices.items["gw_order_b"]
        assert item.enabled is False
        assert item.image == "custom.png"
        assert item.status_timeout_seconds == 3.0

        order = [device.device_id for device in DeviceService().list_devices()]
        assert order.index("gw_order_a") < order.index("gw_order_b")
    finally:
        gw.shutdown(wait_seconds=0)
        restored = get_settings().devices.items.pop("gw_order_b", None)
        assert restored is not None
        assert restored.enabled is False
        assert restored.image == "custom.png"


def test_inprocess_client_maps_unsupported_action_and_missing_task(tmp_path: Path) -> None:
    """进程内客户端把未支持动作和不存在任务映射成标准业务码。"""
    config_file = write_config(
        tmp_path / "gateway.yaml",
        {"pi_err_demo": {"package": "pi", "sim": True}},
    )
    gw = EmbeddedDeviceGateway()
    gw.load(config_file)
    try:
        client = build_standard_client("pi_err_demo")
        with pytest.raises(StandardApiError) as unsupported:
            client.task_action("pause", "T-000000000001")
        assert unsupported.value.code == 41001

        with pytest.raises(StandardApiError) as missing:
            client.get_task("T-NOPE00000000")
        assert missing.value.code == 40401
    finally:
        gw.shutdown(wait_seconds=0)


def test_restart_recovery_marks_unfinished_tasks_failed(tmp_path: Path) -> None:
    """用同一个 SQLite 账本重新加载内置网关时，上次遗留的未结束任务标为 FAILED。"""
    store_path = str(tmp_path / "gateway.sqlite3")
    config_file = write_config(
        tmp_path / "gateway.yaml",
        {"pi_restart_demo": {"package": "pi", "sim": True}},
        store_path=store_path,
    )
    first = EmbeddedDeviceGateway()
    first.load(config_file)
    created = build_standard_client("pi_restart_demo").create_task(
        {"task_type": "power_on", "params": {}, "auto_start": False}
    )
    assert created["status"] == "CREATED"
    first.shutdown(wait_seconds=0)

    second = EmbeddedDeviceGateway()
    second.load(config_file)
    try:
        recovered = build_standard_client("pi_restart_demo").get_task(created["task_id"])
        assert recovered["status"] == "FAILED"
        assert recovered["error"] == {
            "code": "E-GATEWAY-01",
            "message": "网关重启，任务被中断",
        }
    finally:
        second.shutdown(wait_seconds=0)


def test_retention_runner_starts_once_and_stops() -> None:
    """到期清理线程能启动，重复启动不会多开线程，并且能停下。"""
    manager = TaskManager(TaskStore(":memory:"))
    runner = RetentionRunner(manager, retention_days=7)

    runner.start()
    runner.start()
    alive = sum(
        1 for thread in threading.enumerate() if thread.name == "gateway-task-retention"
    )
    assert alive == 1
    assert runner.is_running is True

    runner.stop()

    assert runner.is_running is False
    manager.shutdown()

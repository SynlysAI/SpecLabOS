"""端到端：在回环端口上以模拟模式启动设备网关，平台经网关发现设备并执行 Raman 任务。"""

import socket
import sys
import threading
import time
from pathlib import Path

import pytest
import requests
import uvicorn
import yaml
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.services.gateway_sync_service import GatewaySyncService, fetch_gateway_devices
from main import app

GATEWAY_DIR = Path(__file__).resolve().parent.parent.parent / "device-gateway"
DEVICE_ID = "raman_e2e"
STARTUP_TIMEOUT_SECONDS = 10.0


@pytest.fixture(scope="module")
def gateway_url(tmp_path_factory):
    """在回环地址的空闲端口上以模拟模式启动网关，返回它的地址。

    Args:
        tmp_path_factory: pytest 临时目录工厂，用于存放网关配置文件。

    Returns:
        网关的回环访问地址。
    """
    tmp_path = tmp_path_factory.mktemp("gateway")
    config_file = tmp_path / "gateway.yaml"
    config_file.write_text(
        yaml.safe_dump(
            {
                "server": {"host": "127.0.0.1", "port": 8030},
                "auth": {"token_env": ""},
                "store": {"path": ":memory:", "retention_days": 7},
                "devices": {
                    DEVICE_ID: {
                        "package": "raman",
                        "name": "raman_e2e",
                        "display_order": 4,
                        "sim": True,
                    }
                },
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    sys.path.insert(0, str(GATEWAY_DIR))
    try:
        from gateway.app import create_app
    finally:
        sys.path.remove(str(GATEWAY_DIR))
    gateway_app = create_app(config_file, start_background=False)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(
            gateway_app, host="127.0.0.1", port=port, log_level="warning", ws="none"
        )
    )
    thread = threading.Thread(target=server.run, name="gateway-under-test", daemon=True)
    thread.start()
    try:
        base_url = f"http://127.0.0.1:{port}"
        deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            try:
                if requests.get(f"{base_url}/api/v1/health", timeout=1).status_code == 200:
                    break
            except requests.exceptions.RequestException:
                time.sleep(0.05)
        else:
            raise AssertionError("设备网关没有在限定时间内启动")
        yield base_url
    finally:
        server.should_exit = True
        thread.join(timeout=5)


def test_platform_discovers_and_runs_raman_through_gateway(gateway_url, monkeypatch) -> None:
    """平台经网关发现 Raman、读到它的状态，并通过通用任务接口执行镜头对焦拿回结果。"""
    monkeypatch.setattr(get_settings().gateway, "url", gateway_url)
    live = {"on": True}

    def fetcher(settings):
        """清理阶段返回空清单让平台注销设备，其余时候取网关的真实清单。

        Args:
            settings: 平台配置，含设备网关地址。

        Returns:
            网关暴露的设备清单；清理阶段返回空清单。
        """
        return fetch_gateway_devices(settings) if live["on"] else []

    service = GatewaySyncService(fetcher=fetcher)
    try:
        assert service.sync() == {"synced": [DEVICE_ID], "removed": []}

        client = TestClient(app)
        entry = next(
            item for item in client.get("/api/devices").json()["items"] if item["key"] == DEVICE_ID
        )
        assert entry["adapter_type"] == "standard_api"

        refreshed = client.post(f"/api/devices/{DEVICE_ID}/refresh-status")
        assert refreshed.status_code == 200, refreshed.text
        assert refreshed.json()["status_snapshot"]["state"] == "online"

        catalog = client.get(f"/api/devices/{DEVICE_ID}/catalog").json()
        assert [item["task_type"] for item in catalog["task_types"]] == [
            "camera_focus",
            "capture",
            "get_result",
        ]

        response = client.post(
            f"/api/devices/{DEVICE_ID}/tasks/run",
            json={"task_type": "camera_focus", "params": {"rt": 8000, "rb": 5000, "s": 3}},
        )

        assert response.status_code == 200, response.text
        body = response.json()
        assert body["status"] == "COMPLETED"
        assert body["task_id"].startswith("T-")
        assert body["result"]["data"]["focused"] is True
        assert body["result"]["code"] == 0
        assert body["result"]["msg"]
        live["on"] = False
        assert service.sync() == {"synced": [], "removed": [DEVICE_ID]}
    finally:
        live["on"] = False
        service.sync()

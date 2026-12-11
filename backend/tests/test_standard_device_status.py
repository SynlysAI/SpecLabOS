"""标准接口设备的设备状态读取测试。"""

import pytest

from app.adapters.standard_api_client import StandardApiError
from app.domain.device import DeviceResource
from app.services import device_status_service
from app.services.device_status_service import DeviceStatusService


class FakeClient:
    """内存版标准设备客户端，只实现状态查询。"""

    def __init__(self, result: dict | None = None, error: StandardApiError | None = None) -> None:
        """初始化客户端，result 与 error 二选一。"""
        self._result = result or {}
        self._error = error
        self.timeout: float | None = None

    def with_timeout(self, timeout_seconds: float) -> "FakeClient":
        """记下超时时间并返回自身。"""
        self.timeout = timeout_seconds
        return self

    def get_device_status(self) -> dict:
        """返回预设状态，或抛出预设错误。"""
        if self._error is not None:
            raise self._error
        return dict(self._result)


def _device() -> DeviceResource:
    """构造一台标准接口设备。"""
    return DeviceResource(
        device_id="std-status-device",
        name="标准设备",
        category="标准测试设备",
        adapter_type="standard_api",
    )


@pytest.mark.parametrize(
    "device_status, execution, maintenance",
    [
        ("IDLE", "idle", "available"),
        ("BUSY", "running", "available"),
        ("MAINTENANCE", "idle", "maintenance"),
        ("ERROR", "error", "available"),
    ],
)
def test_standard_device_status_is_mapped(
    monkeypatch,
    device_status: str,
    execution: str,
    maintenance: str,
) -> None:
    """设备状态映射到平台的状态字段。"""
    client = FakeClient(result={"status": device_status})
    monkeypatch.setattr(
        device_status_service,
        "build_standard_client",
        lambda device_id: client,
    )
    device = _device()

    DeviceStatusService().refresh_device(device)

    assert device.connection_status == "online"
    assert device.execution_status == execution
    assert device.maintenance_status == maintenance
    assert "standard_api" in device.status_sources
    assert client.timeout is not None


def test_unreachable_standard_device_is_offline(monkeypatch) -> None:
    """设备连不上时记离线。"""
    client = FakeClient(error=StandardApiError("设备连接失败：/device/status"))
    monkeypatch.setattr(
        device_status_service,
        "build_standard_client",
        lambda device_id: client,
    )
    device = _device()

    DeviceStatusService().refresh_device(device)

    assert device.connection_status == "offline"
    assert "设备连接失败" in device.status_message


def test_standard_device_auth_failure_is_reported(monkeypatch) -> None:
    """认证失败时设备在线但执行状态为错误，原因写进状态说明。"""
    client = FakeClient(
        error=StandardApiError("设备认证失败或无权限，请检查设备令牌", code=40101, http_status=401)
    )
    monkeypatch.setattr(
        device_status_service,
        "build_standard_client",
        lambda device_id: client,
    )
    device = _device()

    DeviceStatusService().refresh_device(device)

    assert device.connection_status == "online"
    assert device.execution_status == "error"
    assert "认证失败" in device.status_message


def test_auth_failure_clears_stale_maintenance_status(monkeypatch) -> None:
    """认证失败时清掉上一轮留下的维护标记。"""
    client = FakeClient(
        error=StandardApiError("设备认证失败或无权限，请检查设备令牌", code=40101, http_status=401)
    )
    monkeypatch.setattr(
        device_status_service,
        "build_standard_client",
        lambda device_id: client,
    )
    device = _device()
    device.maintenance_status = "maintenance"

    DeviceStatusService().refresh_device(device)

    assert device.maintenance_status == "available"
    assert device.execution_status == "error"

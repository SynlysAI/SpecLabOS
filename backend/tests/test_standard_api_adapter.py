"""标准接口设备适配器测试。"""

import asyncio

import pytest

from app.adapters import standard_api_adapter
from app.adapters.standard_api_adapter import (
    StandardApiAdapter,
    StandardTaskTimeoutError,
    wait_for_task,
)
from app.adapters.standard_api_client import StandardApiError
from app.domain.adapter import ExecutionParams


class FakeClient:
    """内存版标准设备客户端，记录调用并返回预设数据。"""

    def __init__(self, tasks: dict[str, dict] | None = None) -> None:
        """初始化客户端。

        Args:
            tasks: 设备侧已有的任务，键是任务 ID。
        """
        self.tasks: dict[str, dict] = tasks or {}
        self.created: list[dict] = []
        self.calls: list[tuple[str, str]] = []
        self.results: dict = {
            "task_id": "T-1",
            "status": "COMPLETED",
            "metrics": [],
            "data": {"ok": True},
            "file_ids": [],
        }
        self.status: dict = {"device_id": "std-1", "status": "IDLE"}
        self.create_error: StandardApiError | None = None
        self.results_error: StandardApiError | None = None

    def create_task(self, payload: dict) -> dict:
        """记录下发的任务并返回设备侧任务对象。"""
        self.created.append(payload)
        if self.create_error is not None:
            raise self.create_error
        task = self.tasks.get("T-1") or {"task_id": "T-1", "status": "RUNNING"}
        self.tasks.setdefault("T-1", dict(task))
        return dict(self.tasks["T-1"])

    def get_task(self, task_id: str) -> dict:
        """返回任务对象。"""
        self.calls.append(("get_task", task_id))
        return dict(self.tasks[task_id])

    def task_action(self, action: str, task_id: str) -> dict:
        """记录控制动作并返回任务对象。"""
        self.calls.append((action, task_id))
        return dict(self.tasks[task_id])

    def get_task_results(self, task_id: str) -> dict:
        """返回任务结果；预设了错误时抛出。"""
        self.calls.append(("get_task_results", task_id))
        if self.results_error is not None:
            raise self.results_error
        return dict(self.results)

    def get_task_files(self, task_id: str) -> dict:
        """返回空的文件清单。"""
        self.calls.append(("get_task_files", task_id))
        return {"items": [], "page": 1, "page_size": 20, "total": 0}

    def get_device_status(self) -> dict:
        """返回设备状态。"""
        self.calls.append(("get_device_status", ""))
        return dict(self.status)


def _params(config: dict, capability_key: str = "std.task_create") -> ExecutionParams:
    """构造带步骤 ID 的执行参数。"""
    return ExecutionParams(
        run_id="run-1",
        device_id="std-1",
        capability_key=capability_key,
        config=config,
        step_id="step-1",
    )


def _execute(
    client: FakeClient,
    config: dict,
    capability_key: str = "std.task_create",
):
    """用假客户端同步执行一次能力调用。"""
    adapter = StandardApiAdapter(client_factory=lambda device_id: client)
    return asyncio.run(adapter.execute(_params(config, capability_key)))


def test_create_task_waits_until_done_and_returns_result() -> None:
    """下发后等到任务完成，结果里带上设备返回的任务结果；小写的状态也能识别。"""
    client = FakeClient(
        {"T-1": {"task_id": "T-1", "status": "completed", "progress": 100, "result_ready": True}}
    )

    result = _execute(client, {"task_type": "acquire", "params": {"sample_name": "S-1"}})

    assert result.success is True
    assert result.data["task_id"] == "T-1"
    assert result.data["status"] == "COMPLETED"
    assert result.data["progress"] == 100
    assert result.data["result"]["data"] == {"ok": True}
    assert client.created[0]["client_task_id"] == "run-1:step-1"
    assert client.created[0]["task_type"] == "acquire"
    assert client.created[0]["params"] == {"sample_name": "S-1"}
    assert client.created[0]["auto_start"] is True
    assert "method_id" not in client.created[0]


def test_create_task_without_wait_returns_created_task() -> None:
    """关闭等待时只创建任务，不查询状态。"""
    client = FakeClient()

    result = _execute(
        client,
        {
            "task_type": "acquire",
            "params": {},
            "wait_until_done": False,
            "method_id": "m-1",
            "remark": "样品 3",
        },
    )

    assert result.success is True
    assert result.data["status"] == "RUNNING"
    assert result.data["task"]["task_id"] == "T-1"
    assert client.calls == []
    assert client.created[0]["method_id"] == "m-1"
    assert client.created[0]["remark"] == "样品 3"


def test_failed_task_fails_step_with_device_message() -> None:
    """任务失败时步骤失败，原因取设备返回的信息。"""
    client = FakeClient(
        {
            "T-1": {
                "task_id": "T-1",
                "status": "FAILED",
                "error": {"code": "E-TEMP", "message": "探头温度超限"},
            }
        }
    )

    result = _execute(client, {"task_type": "acquire"})

    assert result.success is False
    assert result.error == "设备任务失败：探头温度超限"


def test_failed_task_without_error_still_reports_reason() -> None:
    """任务失败但设备没有带错误信息时，仍然有一条可读的原因。"""
    client = FakeClient({"T-1": {"task_id": "T-1", "status": "FAILED", "error": None}})

    result = _execute(client, {"task_type": "acquire"})

    assert result.success is False
    assert result.error == "设备任务失败：FAILED"


def test_canceled_task_fails_step() -> None:
    """任务被取消时步骤失败。"""
    client = FakeClient(
        {
            "T-1": {
                "task_id": "T-1",
                "status": "CANCELED",
                "error": {"code": None, "message": "操作员停止"},
            }
        }
    )

    result = _execute(client, {"task_type": "acquire"})

    assert result.success is False
    assert result.error == "设备任务被取消：操作员停止"


def _freeze_clock(monkeypatch) -> dict:
    """把适配器里的时钟和睡眠换成不等待的假实现。"""
    now = {"value": 0.0}

    def fake_sleep(seconds: float) -> None:
        now["value"] += seconds

    monkeypatch.setattr(standard_api_adapter, "_clock", lambda: now["value"])
    monkeypatch.setattr(standard_api_adapter, "_sleep", fake_sleep)
    return now


def test_wait_timeout_stops_device_task(monkeypatch) -> None:
    """等待超时后停止设备上的任务，并报告超时。"""
    _freeze_clock(monkeypatch)
    client = FakeClient({"T-1": {"task_id": "T-1", "status": "RUNNING"}})

    with pytest.raises(StandardTaskTimeoutError) as exc_info:
        wait_for_task(
            client,
            "T-1",
            poll_interval_seconds=5,
            timeout_seconds=20,
            stop_on_timeout=True,
        )

    assert "超时" in exc_info.value.message
    assert ("stop", "T-1") in client.calls


def test_wait_timeout_keeps_task_when_stop_disabled(monkeypatch) -> None:
    """关闭"超时后停止"时不去动设备上的任务。"""
    _freeze_clock(monkeypatch)
    client = FakeClient({"T-1": {"task_id": "T-1", "status": "RUNNING"}})

    with pytest.raises(StandardTaskTimeoutError):
        wait_for_task(
            client,
            "T-1",
            poll_interval_seconds=5,
            timeout_seconds=20,
            stop_on_timeout=False,
        )

    assert ("stop", "T-1") not in client.calls


def test_device_business_error_fails_step() -> None:
    """设备返回业务错误时步骤失败，原因照搬。"""
    client = FakeClient()
    client.create_error = StandardApiError("设备忙：正在执行其他任务", code=41002)

    result = _execute(client, {"task_type": "acquire"})

    assert result.success is False
    assert result.error == "设备忙：正在执行其他任务"


def test_task_action_invokes_device_control() -> None:
    """停止任务走设备的任务控制接口。"""
    client = FakeClient({"T-9": {"task_id": "T-9", "status": "RUNNING"}})

    result = _execute(client, {"task_id": "T-9"}, "std.task_stop")

    assert result.success is True
    assert client.calls == [("stop", "T-9")]


def test_query_actions_call_device() -> None:
    """查询状态、文件清单和设备状态分别调对应接口。"""
    client = FakeClient({"T-9": {"task_id": "T-9", "status": "RUNNING"}})

    status = _execute(client, {"task_id": "T-9"}, "std.task_status")
    files = _execute(client, {"task_id": "T-9"}, "std.task_files")
    device = _execute(client, {}, "std.device_status")

    assert status.data["task_id"] == "T-9"
    assert files.data["total"] == 0
    assert device.data["status"] == "IDLE"


def test_missing_task_id_is_reported() -> None:
    """控制与查询类动作缺任务 ID 时给出原因。"""
    result = _execute(FakeClient(), {}, "std.task_status")

    assert result.success is False
    assert "task_id" in result.error


def test_unknown_action_is_reported() -> None:
    """能力键最后一段不是标准动作时拒绝执行。"""
    result = _execute(FakeClient(), {}, "std.unknown")

    assert result.success is False
    assert "不支持" in result.error


def test_supports_capability_recognizes_standard_actions() -> None:
    """只有标准动作才算这个适配器支持的能力。"""
    adapter = StandardApiAdapter()

    assert adapter.supports_capability("std.task_create") is True
    assert adapter.supports_capability("nmr.start_task") is False


def test_create_task_records_result_error_when_fetching_results_fails() -> None:
    """任务成功但取结果失败时步骤仍成功，且结果里写明 result_error。"""
    client = FakeClient(
        {"T-1": {"task_id": "T-1", "status": "COMPLETED", "progress": 100, "result_ready": True}}
    )
    client.results_error = StandardApiError("结果服务响应超时")

    result = _execute(client, {"task_type": "acquire"})

    assert result.success is True
    assert result.data["task_id"] == "T-1"
    assert result.data["status"] == "COMPLETED"
    assert "result" not in result.data
    assert result.data["result_error"] == "结果服务响应超时"

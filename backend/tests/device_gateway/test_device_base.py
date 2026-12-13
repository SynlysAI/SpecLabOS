"""设备包契约测试：设备基类、任务上下文与任务类型声明。"""

import time

import pytest

from app.device_gateway.device_base import (
    GATEWAY_CAPABILITIES,
    Device,
    DeviceInstance,
    DeviceProfile,
    TaskContext,
    task_type,
)
from app.device_gateway.errors import TaskCanceled

PING_SCHEMA = {"type": "object", "properties": {"n": {"type": "integer"}}}
RESULT_SCHEMA = {"type": "object"}


def _sample_device_class():
    """构造一个最小的设备类，供契约测试使用。"""

    class SampleDevice(Device):
        """样例设备。"""

        def get_status(self) -> dict:
            """样例设备总是空闲。"""
            return {"status": "IDLE"}

        @task_type(
            "ping",
            name="连通测试",
            params_schema=PING_SCHEMA,
            result_schema=RESULT_SCHEMA,
            description="调一次设备",
        )
        def ping(self, params: dict, task: TaskContext) -> dict:
            """回显参数。"""
            return {"n": params.get("n", 0)}

    return SampleDevice


def _profile() -> DeviceProfile:
    """返回样例设备的类型声明。"""
    return DeviceProfile(
        device_type="Sample",
        vendor="sample",
        model="S-1",
        category="样例设备",
        description="样例",
    )


def test_task_types_are_collected_from_decorated_methods() -> None:
    """带 @task_type 的方法被登记成任务类型，并能通过它调到方法。"""
    device = _sample_device_class()(
        DeviceInstance(device_id="sample-01", package="sample"), _profile()
    )

    specs = device.task_types()

    assert list(specs) == ["ping"]
    assert specs["ping"].name == "连通测试"
    assert specs["ping"].params_schema == PING_SCHEMA
    assert specs["ping"].result_schema == RESULT_SCHEMA
    assert specs["ping"].run({"n": 3}, TaskContext("T-1", {"n": 3})) == {"n": 3}


def test_get_info_follows_the_standard() -> None:
    """设备信息带齐标准要求的字段，能力声明是网关固定的四个。"""
    device = _sample_device_class()(
        DeviceInstance(device_id="sample-01", package="sample"), _profile()
    )

    info = device.get_info()

    assert info["device_id"] == "sample-01"
    assert info["vendor"] == "sample"
    assert info["model"] == "S-1"
    assert info["serial_number"] == "unknown"
    assert info["firmware_version"] == "unknown"
    assert info["api_version"] == "1.0"
    assert info["capabilities"] == list(GATEWAY_CAPABILITIES)
    assert info["support_callback"] is False
    assert info["support_queue"] is False
    assert info["description"] == "样例"
    assert info["task_types"] == [
        {
            "task_type": "ping",
            "name": "连通测试",
            "params_schema": PING_SCHEMA,
            "result_schema": RESULT_SCHEMA,
            "description": "调一次设备",
        }
    ]


def test_duplicate_task_type_is_rejected() -> None:
    """同一种任务类型声明两次时，构造设备就报错。"""

    class BrokenDevice(Device):
        """重复声明的设备。"""

        def get_status(self) -> dict:
            """总是空闲。"""
            return {"status": "IDLE"}

        @task_type("ping", name="连通测试一")
        def ping_one(self, params: dict, task: TaskContext) -> dict:
            """第一个。"""
            return {}

        @task_type("ping", name="连通测试二")
        def ping_two(self, params: dict, task: TaskContext) -> dict:
            """第二个。"""
            return {}

    with pytest.raises(ValueError, match="重复声明了任务类型 ping"):
        BrokenDevice(DeviceInstance(device_id="broken", package="broken"), _profile())


def test_files_are_empty_by_default() -> None:
    """没实现文件方法的设备包，文件列表为空，读取时报文件不存在。"""
    device = _sample_device_class()(
        DeviceInstance(device_id="sample-01", package="sample"), _profile()
    )

    assert device.list_files({"task_type": "ping"}) == []
    with pytest.raises(KeyError):
        device.read_file({"task_type": "ping"}, "F-0001")


def test_sleep_raises_immediately_after_cancel() -> None:
    """收到停止请求后，sleep 立即抛 TaskCanceled，不再等满。"""
    context = TaskContext("T-1", {})
    context.request_cancel()
    started = time.monotonic()

    with pytest.raises(TaskCanceled):
        context.sleep(30)

    assert context.cancel_requested is True
    assert time.monotonic() - started < 1


def test_sleep_waits_when_not_canceled() -> None:
    """没有停止请求时 sleep 正常等待，不抛异常。"""
    context = TaskContext("T-1", {})
    started = time.monotonic()

    context.sleep(0.1)

    # 定时器有精度误差，留一点余量
    assert time.monotonic() - started >= 0.08


def test_report_clamps_and_forwards_progress() -> None:
    """上报的进度被限制在 0 到 100，并连同当前步骤交给回调。"""
    calls: list[tuple[int, str]] = []
    context = TaskContext("T-1", {}, on_progress=lambda progress, step: calls.append((progress, step)))

    context.report(150, "过半")
    context.report(-5)
    context.report(40, "采集")

    assert calls == [(100, "过半"), (0, ""), (40, "采集")]


def test_stop_callbacks_run_once() -> None:
    """停止函数只在第一次停止请求时被调用。"""
    calls: list[str] = []
    context = TaskContext("T-1", {})
    context.on_stop(lambda: calls.append("一"))
    context.on_stop(lambda: calls.append("二"))

    context.request_cancel()
    context.request_cancel()

    assert calls == ["一", "二"]


def test_stop_callback_registered_after_cancel_runs_at_once() -> None:
    """停止请求之后才登记的停止函数立即执行，不会漏掉。"""
    calls: list[str] = []
    context = TaskContext("T-1", {})
    context.request_cancel()

    context.on_stop(lambda: calls.append("迟到的"))

    assert calls == ["迟到的"]


def test_failing_stop_callback_does_not_block_others() -> None:
    """一个停止函数抛异常，不影响停止请求本身和其它停止函数。"""

    def boom() -> None:
        """故意失败。"""
        raise RuntimeError("厂商停止接口挂了")

    calls: list[str] = []
    context = TaskContext("T-1", {})
    context.on_stop(boom)
    context.on_stop(lambda: calls.append("二"))

    context.request_cancel()

    assert calls == ["二"]
    assert context.cancel_requested is True


def test_raise_if_canceled() -> None:
    """没收到停止请求时什么都不做，收到后抛 TaskCanceled。"""
    context = TaskContext("T-1", {})
    context.raise_if_canceled()
    context.request_cancel()

    with pytest.raises(TaskCanceled):
        context.raise_if_canceled()


def test_take_cancel_sets_flag_and_drains_callbacks_once() -> None:
    """take_cancel 置位取消标志并取走停止函数而不执行，再次调用返回空列表。"""
    calls: list[str] = []
    context = TaskContext("T-1", {})
    context.on_stop(lambda: calls.append("一"))
    context.on_stop(lambda: calls.append("二"))

    first = context.take_cancel()

    assert context.cancel_requested is True
    assert len(first) == 2
    assert calls == []
    assert context.take_cancel() == []
    for callback in first:
        callback()
    assert calls == ["一", "二"]

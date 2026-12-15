"""任务账本与任务管理器测试。"""

import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app.device_gateway.device_base import DeviceInstance, TaskContext, task_type
from app.device_gateway.envelope import now_text
from app.device_gateway.errors import DeviceError, DeviceUnreachable
from app.device_gateway.loader import load_package
from app.device_gateway.store import TaskStore
from app.device_gateway.tasks import CANCELED_ERROR, RESTART_ERROR, TaskError, TaskManager
from tests.device_gateway.support import TEMPLATE_DIR

TERMINAL = ("COMPLETED", "FAILED", "CANCELED")
HOOK_CALLS: list[str] = []


def _load_demo():
    """返回设备包模板的类型声明和设备类。"""
    spec = load_package(TEMPLATE_DIR)
    return spec.profile, spec.device_class


def _demo_device(device_id: str = "demo-01"):
    """用设备包模板构造一台示例设备。"""
    profile, device_class = _load_demo()
    return device_class(DeviceInstance(device_id=device_id, package="demo"), profile)


def _wait_until(predicate, timeout: float = 5.0) -> None:
    """轮询到条件成立，超时则失败。

    Args:
        predicate: 条件。
        timeout: 最长等待秒数。
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError("等待条件成立超时")


def _wait_terminal(manager: TaskManager, device, task_id: str) -> dict:
    """等任务进入终态并返回任务对象。"""
    _wait_until(lambda: manager.get_task(device, task_id)["status"] in TERMINAL)
    return manager.get_task(device, task_id)


@pytest.fixture
def setup():
    """提供一台示例设备和一个用内存账本的任务管理器。"""
    device = _demo_device()
    manager = TaskManager(TaskStore(":memory:"))
    yield device, manager
    manager.shutdown(wait_seconds=0)


def _try_create(setup, index: int):
    """尝试创建一个耗时任务，返回任务对象或抛出的 TaskError。

    Args:
        setup: 夹具返回的（设备，任务管理器）。
        index: 线程序号，未使用。
    """
    device, manager = setup
    try:
        return manager.create_task(
            device, {"task_type": "long_run", "params": {"seconds": 1}, "auto_start": True}
        )
    except TaskError as exc:
        return exc


def test_short_task_runs_to_completion(setup) -> None:
    """瞬时任务创建后进入执行，很快完成并带上结果。"""
    device, manager = setup

    created = manager.create_task(
        device,
        {"task_type": "measure", "params": {"sample": "S-001"}, "auto_start": True},
    )

    assert created["status"] in ("RUNNING", "COMPLETED")
    assert created["task_id"].startswith("T-") and len(created["task_id"]) == 14
    assert created["params"] == {"sample": "S-001"}
    assert created["client_task_id"] is None
    assert created["started_at"]
    final = _wait_terminal(manager, device, created["task_id"])
    assert final["status"] == "COMPLETED"
    assert final["progress"] == 100
    assert final["step"] == ""
    assert final["result_ready"] is True
    assert final["error"] is None
    assert final["ended_at"]
    assert manager.get_results(device, created["task_id"])["data"] == {
        "sample": "S-001",
        "scans": 10,
        "serial": 1,
        "value": 42.5,
    }
    assert manager.current_task_id("demo-01") is None


def test_task_without_auto_start_waits_for_start(setup) -> None:
    """不自动启动的任务停在 CREATED，启动后执行；已结束后再启动返回 40901。"""
    device, manager = setup

    created = manager.create_task(device, {"task_type": "measure", "params": {"sample": "S-002"}})

    assert created["status"] == "CREATED"
    assert created["started_at"] is None
    assert manager.start_task(device, created["task_id"])["status"] == "RUNNING"
    assert _wait_terminal(manager, device, created["task_id"])["status"] == "COMPLETED"
    with pytest.raises(TaskError) as exc_info:
        manager.start_task(device, created["task_id"])
    assert exc_info.value.code == 40901


def test_unknown_task_type_is_rejected(setup) -> None:
    """任务类型不在设备的任务类型清单里时返回 40001。"""
    device, manager = setup

    with pytest.raises(TaskError) as exc_info:
        manager.create_task(device, {"task_type": "no-such", "auto_start": True})

    assert exc_info.value.code == 40001
    assert exc_info.value.message == "不支持的任务类型：no-such"


def test_missing_required_param_is_rejected_in_chinese(setup) -> None:
    """缺必填参数时返回 40001，说明是中文并点出参数名。"""
    device, manager = setup

    with pytest.raises(TaskError) as exc_info:
        manager.create_task(device, {"task_type": "measure", "params": {}})

    assert exc_info.value.code == 40001
    assert exc_info.value.message == "任务参数不合法：缺少必填参数 sample"


def test_param_type_mismatch_is_rejected(setup) -> None:
    """参数类型不符合定义时返回 40001。"""
    device, manager = setup

    with pytest.raises(TaskError) as exc_info:
        manager.create_task(
            device, {"task_type": "measure", "params": {"sample": "S", "scans": "many"}}
        )

    assert exc_info.value.code == 40001
    assert "scans" in exc_info.value.message


def test_same_client_task_id_returns_existing_task(setup) -> None:
    """同一幂等键重复提交时返回已有任务，不新建。"""
    device, manager = setup
    payload = {"task_type": "measure", "params": {"sample": "S-003"}, "auto_start": True}

    first = manager.create_task(device, {**payload, "client_task_id": "run-1:step-1"})
    _wait_terminal(manager, device, first["task_id"])
    second = manager.create_task(
        device,
        {**payload, "params": {"sample": "S-004"}, "client_task_id": "run-1:step-1"},
    )

    assert second["task_id"] == first["task_id"]
    assert second["params"] == {"sample": "S-003"}
    assert manager.list_tasks(device)[1] == 1


def test_busy_device_rejects_create_and_start(setup) -> None:
    """设备有任务在执行时，创建任务和启动任务都返回 41002。"""
    device, manager = setup
    waiting = manager.create_task(device, {"task_type": "measure", "params": {"sample": "S-005"}})
    running = manager.create_task(
        device, {"task_type": "long_run", "params": {"seconds": 1}, "auto_start": True}
    )

    with pytest.raises(TaskError) as exc_info:
        manager.create_task(device, {"task_type": "measure", "params": {"sample": "S-006"}})
    assert exc_info.value.code == 41002
    assert running["task_id"] in exc_info.value.message
    with pytest.raises(TaskError) as exc_info:
        manager.start_task(device, waiting["task_id"])
    assert exc_info.value.code == 41002
    assert manager.current_task_id("demo-01") == running["task_id"]


def test_concurrent_create_leaves_single_running_task(setup) -> None:
    """八个线程同时创建任务：只有一个成功，其余都是 41002，账本里只有一条。"""
    device, manager = setup

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda index: _try_create(setup, index), range(8)))

    created = [item for item in results if not isinstance(item, TaskError)]
    rejected = [item for item in results if isinstance(item, TaskError)]
    assert len(created) == 1
    assert len(rejected) == 7
    assert all(item.code == 41002 for item in rejected)
    assert manager.list_tasks(device)[1] == 1


def test_stop_created_task_cancels_at_once(setup) -> None:
    """停止还没启动的任务立即变成 CANCELED；再停止返回 40901。"""
    device, manager = setup
    created = manager.create_task(device, {"task_type": "measure", "params": {"sample": "S-007"}})

    stopped = manager.stop_task(device, created["task_id"])

    assert stopped["status"] == "CANCELED"
    assert stopped["error"] == CANCELED_ERROR
    with pytest.raises(TaskError) as exc_info:
        manager.stop_task(device, created["task_id"])
    assert exc_info.value.code == 40901


def test_stop_running_task_returns_fast_and_ends_canceled(setup) -> None:
    """停止执行中的任务：接口很快返回，任务最终是 CANCELED，设备随后能接新任务。"""
    device, manager = setup
    running = manager.create_task(
        device, {"task_type": "long_run", "params": {"seconds": 5}, "auto_start": True}
    )
    _wait_until(lambda: manager.get_task(device, running["task_id"])["progress"] > 0)

    started = time.monotonic()
    stopped = manager.stop_task(device, running["task_id"])

    assert time.monotonic() - started < 3
    assert stopped["task_id"] == running["task_id"]
    final = _wait_terminal(manager, device, running["task_id"])
    assert final["status"] == "CANCELED"
    assert final["error"] == CANCELED_ERROR
    assert manager.current_task_id("demo-01") is None
    following = manager.create_task(
        device, {"task_type": "measure", "params": {"sample": "after"}, "auto_start": True}
    )
    assert _wait_terminal(manager, device, following["task_id"])["status"] == "COMPLETED"


def test_stop_hook_registered_by_task_is_called() -> None:
    """任务用 on_stop 登记的停止函数，在停止请求到来时被调用。"""
    HOOK_CALLS.clear()
    profile, device_class = _load_demo()

    class HookDevice(device_class):
        """带停止钩子的示例设备。"""

        @task_type("hooked_run", name="带停止钩子的耗时任务")
        def hooked_run(self, params: dict, task: TaskContext) -> dict:
            """登记停止函数后长跑。"""
            task.on_stop(lambda: HOOK_CALLS.append(task.task_id))
            task.report(10, "运行中")
            for _ in range(100):
                task.sleep(0.05)
            return {"done": True}

    device = HookDevice(DeviceInstance(device_id="demo-hook", package="demo"), profile)
    manager = TaskManager(TaskStore(":memory:"))
    running = manager.create_task(device, {"task_type": "hooked_run", "auto_start": True})
    _wait_until(lambda: manager.get_task(device, running["task_id"])["progress"] > 0)

    manager.stop_task(device, running["task_id"])

    _wait_until(lambda: HOOK_CALLS == [running["task_id"]])
    assert HOOK_CALLS == [running["task_id"]]
    assert _wait_terminal(manager, device, running["task_id"])["status"] == "CANCELED"
    manager.shutdown()


def test_slow_stop_hook_does_not_block_stop_task() -> None:
    """停止函数很慢时，stop_task 仍在 1 秒内返回，不被回调拖住。"""
    profile, device_class = _load_demo()
    hook_started = threading.Event()

    class SlowStopDevice(device_class):
        """停止函数阻塞 3 秒的示例设备。"""

        @task_type("slow_stop_run", name="慢停止任务")
        def slow_stop_run(self, params: dict, task: TaskContext) -> dict:
            """登记一个耗时 3 秒的停止函数。"""

            def slow_stop() -> None:
                """模拟慢响应的厂商停止接口。"""
                hook_started.set()
                time.sleep(3)

            task.on_stop(slow_stop)
            task.report(10, "运行中")
            for _ in range(100):
                task.sleep(0.05)
            return {"done": True}

    device = SlowStopDevice(DeviceInstance(device_id="demo-slow-stop", package="demo"), profile)
    manager = TaskManager(TaskStore(":memory:"))
    running = manager.create_task(device, {"task_type": "slow_stop_run", "auto_start": True})
    _wait_until(lambda: manager.get_task(device, running["task_id"])["progress"] > 0)

    started = time.monotonic()
    stopped = manager.stop_task(device, running["task_id"])
    elapsed = time.monotonic() - started

    assert elapsed < 1.0
    assert stopped["task_id"] == running["task_id"]
    assert hook_started.wait(timeout=2.0)
    assert _wait_terminal(manager, device, running["task_id"])["status"] == "CANCELED"
    manager.shutdown(wait_seconds=0)


def test_failed_task_carries_device_error(setup) -> None:
    """设备包抛 DeviceError 时任务记为失败并带上原因，结果接口能返回状态。"""
    device, manager = setup
    created = manager.create_task(device, {"task_type": "fail", "auto_start": True})

    final = _wait_terminal(manager, device, created["task_id"])

    assert final["status"] == "FAILED"
    assert final["error"] == {"code": "E-DEVICE-01", "message": "示例故障：缺试剂"}
    results = manager.get_results(device, created["task_id"])
    assert results["status"] == "FAILED"
    assert results["data"] == {}


def test_results_are_not_ready_before_completion(setup) -> None:
    """任务还没结束时取结果返回 40901。"""
    device, manager = setup
    created = manager.create_task(
        device, {"task_type": "long_run", "params": {"seconds": 1}, "auto_start": True}
    )

    with pytest.raises(TaskError) as exc_info:
        manager.get_results(device, created["task_id"])

    assert exc_info.value.code == 40901


def test_get_task_of_other_device_is_not_found(setup) -> None:
    """用另一台设备查这个任务时返回 40401。"""
    device, manager = setup
    created = manager.create_task(
        device, {"task_type": "measure", "params": {"sample": "S-008"}, "auto_start": True}
    )
    _wait_terminal(manager, device, created["task_id"])

    with pytest.raises(TaskError) as exc_info:
        manager.get_task(_demo_device("demo-02"), created["task_id"])

    assert exc_info.value.code == 40401


def test_list_tasks_filters_and_paginates(setup) -> None:
    """任务列表最新的在前，可按状态与任务类型过滤，并分页。"""
    device, manager = setup
    for index in range(3):
        created = manager.create_task(
            device,
            {"task_type": "measure", "params": {"sample": f"S-01{index}"}, "auto_start": True},
        )
        _wait_terminal(manager, device, created["task_id"])
    running = manager.create_task(
        device, {"task_type": "long_run", "params": {"seconds": 1}, "auto_start": True}
    )

    items, total = manager.list_tasks(device)
    assert total == 4
    assert items[0]["task_id"] == running["task_id"]
    assert items[0]["status"] == "RUNNING"
    finished, total = manager.list_tasks(device, status="COMPLETED")
    assert total == 3
    assert [item["task_type"] for item in finished] == ["measure"] * 3
    page, total = manager.list_tasks(device, page=2, page_size=2)
    assert total == 4
    assert len(page) == 2
    long_runs, total = manager.list_tasks(device, task_type="long_run")
    assert total == 1
    assert "result" not in long_runs[0]
    assert "device_id" not in long_runs[0]


def _stored_task(task_id: str, status: str, *, ended_at: str | None) -> dict:
    """构造一条直接写进账本的任务记录。

    Args:
        task_id: 任务 ID。
        status: 状态。
        ended_at: 结束时间，未结束时为 None。

    Returns:
        账本记录。
    """
    return {
        "task_id": task_id,
        "device_id": "demo-01",
        "client_task_id": None,
        "task_type": "measure",
        "status": status,
        "params": {"sample": "old"},
        "created_at": "2020-01-01T00:00:00+00:00",
        "started_at": "2020-01-01T00:00:01+00:00" if status != "CREATED" else None,
        "ended_at": ended_at,
    }


def test_recover_after_restart_marks_unfinished_failed(tmp_path: Path) -> None:
    """重启后，上次没结束的任务标为失败并注明原因；已结束的不动，设备能接新任务。"""
    store_path = str(tmp_path / "gateway.sqlite3")
    store = TaskStore(store_path)
    store.insert(_stored_task("T-OLD00000001", "CREATED", ended_at=None))
    store.insert(_stored_task("T-OLD00000002", "RUNNING", ended_at=None))
    store.insert(_stored_task("T-OLD00000003", "COMPLETED", ended_at="2020-01-01T00:01:00+00:00"))
    store.close()
    device = _demo_device()
    manager = TaskManager(TaskStore(store_path))

    assert manager.recover_after_restart() == 2
    for task_id in ("T-OLD00000001", "T-OLD00000002"):
        record = manager.get_task(device, task_id)
        assert record["status"] == "FAILED"
        assert record["error"] == RESTART_ERROR
        assert record["result_ready"] is True
        assert record["ended_at"]
    assert manager.get_task(device, "T-OLD00000003")["status"] == "COMPLETED"
    assert manager.recover_after_restart() == 0
    following = manager.create_task(
        device, {"task_type": "measure", "params": {"sample": "after-restart"}, "auto_start": True}
    )
    assert _wait_terminal(manager, device, following["task_id"])["status"] == "COMPLETED"
    manager.shutdown()


def test_cleanup_deletes_only_old_finished_tasks() -> None:
    """到期清理只删超过保留天数的已结束任务，未结束的和最近的不动。"""
    store = TaskStore(":memory:")
    old = "2020-01-01T00:00:00+00:00"
    store.insert({**_stored_task("T-OLD00000001", "COMPLETED", ended_at=old), "result_ready": True})
    store.insert(_stored_task("T-OLD00000002", "CREATED", ended_at=None))
    store.insert(
        {**_stored_task("T-NEW00000003", "COMPLETED", ended_at=now_text()), "result_ready": True}
    )
    manager = TaskManager(store)

    assert manager.cleanup(7) == 1

    assert store.get("T-OLD00000001") is None
    assert store.get("T-OLD00000002") is not None
    assert store.get("T-NEW00000003") is not None


def test_stop_task_stuck_in_uncancelable_call() -> None:
    """停止卡在不响应取消调用里的任务：接口快回、阻塞期间判忙、结束后保持原终态。"""
    profile, device_class = _load_demo()

    class StuckDevice(device_class):
        """任务方法不检查停止请求的示例设备。"""

        @task_type("stuck_run", name="不响应停止的耗时任务")
        def stuck_run(self, params: dict, task: TaskContext) -> dict:
            """直接阻塞在系统睡眠里，不协作检查停止请求。"""
            time.sleep(1.5)
            return {"done": True}

    device = StuckDevice(DeviceInstance(device_id="demo-stuck", package="demo"), profile)
    manager = TaskManager(TaskStore(":memory:"))
    running = manager.create_task(device, {"task_type": "stuck_run", "auto_start": True})

    started = time.monotonic()
    stopped = manager.stop_task(device, running["task_id"])

    assert time.monotonic() - started < 3
    assert stopped["task_id"] == running["task_id"]
    assert manager.current_task_id("demo-stuck") == running["task_id"]
    with pytest.raises(TaskError) as exc_info:
        manager.create_task(device, {"task_type": "stuck_run", "auto_start": True})
    assert exc_info.value.code == 41002
    final = _wait_terminal(manager, device, running["task_id"])
    assert final["status"] == "COMPLETED"
    assert final["result_ready"] is True
    _wait_until(lambda: manager.current_task_id("demo-stuck") is None)
    manager.shutdown()


def test_unexpected_exception_marks_failed_and_frees_device() -> None:
    """设备包抛未预期异常时记为 FAILED 并带 E-GATEWAY-02，设备随后能接新任务。"""
    profile, device_class = _load_demo()

    class BoomDevice(device_class):
        """抛未预期异常的示例设备。"""

        @task_type("boom", name="抛运行时错误的任务")
        def boom(self, params: dict, task: TaskContext) -> dict:
            """直接抛 RuntimeError。"""
            raise RuntimeError("示例炸裂")

    device = BoomDevice(DeviceInstance(device_id="demo-boom", package="demo"), profile)
    manager = TaskManager(TaskStore(":memory:"))
    created = manager.create_task(device, {"task_type": "boom", "auto_start": True})

    final = _wait_terminal(manager, device, created["task_id"])

    assert final["status"] == "FAILED"
    assert final["error"]["code"] == "E-GATEWAY-02"
    assert final["error"]["message"].startswith("设备包执行出错")
    following = manager.create_task(
        device, {"task_type": "measure", "params": {"sample": "after-boom"}, "auto_start": True}
    )
    assert _wait_terminal(manager, device, following["task_id"])["status"] == "COMPLETED"
    manager.shutdown()


def test_unreachable_marks_failed_and_frees_device() -> None:
    """设备接口不可达时记为 FAILED 并带 E-UNREACHABLE，设备随后能接新任务。"""
    profile, device_class = _load_demo()

    class DownDevice(device_class):
        """接口不可达的示例设备。"""

        @task_type("unreachable_run", name="接口不可达的任务")
        def unreachable_run(self, params: dict, task: TaskContext) -> dict:
            """直接抛 DeviceUnreachable。"""
            raise DeviceUnreachable("示例设备接口连不上")

    device = DownDevice(DeviceInstance(device_id="demo-down", package="demo"), profile)
    manager = TaskManager(TaskStore(":memory:"))
    created = manager.create_task(device, {"task_type": "unreachable_run", "auto_start": True})

    final = _wait_terminal(manager, device, created["task_id"])

    assert final["status"] == "FAILED"
    assert final["error"]["code"] == "E-UNREACHABLE"
    following = manager.create_task(
        device, {"task_type": "measure", "params": {"sample": "after-down"}, "auto_start": True}
    )
    assert _wait_terminal(manager, device, following["task_id"])["status"] == "COMPLETED"
    manager.shutdown()


def test_store_write_failure_does_not_block_device(setup) -> None:
    """账本写终态失败时设备仍会释放，不会一直判忙。"""
    device, manager = setup

    def broken_update(task_id: str, **fields) -> None:
        """模拟账本写入失败。

        Args:
            task_id: 任务 ID。
            fields: 要更新的列。
        """
        raise sqlite3.OperationalError("database is locked")

    original_update = manager._store.update
    manager._store.update = broken_update
    created = manager.create_task(
        device, {"task_type": "measure", "params": {"sample": "S-009"}, "auto_start": True}
    )
    _wait_until(lambda: manager.current_task_id("demo-01") is None)

    manager._store.update = original_update
    assert manager.get_task(device, created["task_id"])["status"] == "RUNNING"
    following = manager.create_task(
        device, {"task_type": "measure", "params": {"sample": "S-010"}, "auto_start": True}
    )
    assert _wait_terminal(manager, device, following["task_id"])["status"] == "COMPLETED"


def test_shutdown_requests_stop_and_waits() -> None:
    """shutdown 先对在跑的任务发停止请求再等待：停止函数被调用，任务最终 CANCELED。"""
    HOOK_CALLS.clear()
    profile, device_class = _load_demo()

    class HookDevice(device_class):
        """带停止钩子的示例设备。"""

        @task_type("hooked_run", name="带停止钩子的耗时任务")
        def hooked_run(self, params: dict, task: TaskContext) -> dict:
            """登记停止函数后长跑。"""
            task.on_stop(lambda: HOOK_CALLS.append(task.task_id))
            task.report(10, "运行中")
            for _ in range(100):
                task.sleep(0.05)
            return {"done": True}

    device = HookDevice(DeviceInstance(device_id="demo-hook", package="demo"), profile)
    manager = TaskManager(TaskStore(":memory:"))
    running = manager.create_task(device, {"task_type": "hooked_run", "auto_start": True})
    _wait_until(lambda: manager.get_task(device, running["task_id"])["progress"] > 0)

    manager.shutdown()

    _wait_until(lambda: HOOK_CALLS == [running["task_id"]])
    assert HOOK_CALLS == [running["task_id"]]
    assert _wait_terminal(manager, device, running["task_id"])["status"] == "CANCELED"


def test_terminal_write_and_busy_release_are_atomic(setup) -> None:
    """写终态与释放设备忙状态在同一锁块内：终态写入后首次放锁时可立刻建新任务，不会被 41002 拦住。"""
    device, manager = setup
    pending_check = threading.Event()
    checked = threading.Event()
    probe_result: dict = {}
    original_update = manager._store.update
    real_lock = manager._lock

    class ReleaseProbeLock:
        """在终态写入后的首次放锁瞬间探测忙状态并尝试创建新任务。"""

        def __enter__(self):
            """委托加锁。

            Returns:
                底层的可重入锁。
            """
            return real_lock.__enter__()

        def __exit__(self, exc_type, exc, tb):
            """委托放锁；若刚刚写完终态，立刻在锁外尝试创建下一个任务。

            Args:
                exc_type: 异常类型。
                exc: 异常实例。
                tb: 异常回溯对象。

            Returns:
                底层锁退出的返回值。
            """
            result = real_lock.__exit__(exc_type, exc, tb)
            if pending_check.is_set():
                pending_check.clear()
                probe_result["current_task_id"] = manager.current_task_id(device.device_id)
                try:
                    probe_result["following"] = manager.create_task(
                        device,
                        {"task_type": "measure", "params": {"sample": "S-A2-2"}, "auto_start": True},
                    )
                except Exception as err:  # noqa: BLE001 - 记录探测结果供主线程断言
                    probe_result["error"] = err
                finally:
                    checked.set()
            return result

    def hooked_update(task_id: str, **fields) -> None:
        """写完终态后标记待探测。

        Args:
            task_id: 任务 ID。
            fields: 要更新的列。
        """
        original_update(task_id, **fields)
        if fields.get("status") in TERMINAL and not checked.is_set():
            pending_check.set()

    manager._lock = ReleaseProbeLock()
    manager._store.update = hooked_update
    first = manager.create_task(
        device, {"task_type": "measure", "params": {"sample": "S-A2-1"}, "auto_start": True}
    )
    assert _wait_terminal(manager, device, first["task_id"])["status"] == "COMPLETED"
    assert checked.wait(timeout=5.0)
    assert "error" not in probe_result, f"写终态后放锁时仍被判忙：{probe_result.get('error')}"
    assert probe_result["current_task_id"] is None
    assert _wait_terminal(manager, device, probe_result["following"]["task_id"])["status"] == "COMPLETED"


def test_list_files_maps_device_errors_and_drops_missing_file_id(setup, monkeypatch) -> None:
    """列文件时 DeviceError 映射 42001、DeviceUnreachable 映射 50001，缺 file_id 的条目被丢弃。"""
    device, manager = setup
    created = manager.create_task(
        device, {"task_type": "measure", "params": {"sample": "S-A4"}, "auto_start": True}
    )
    _wait_terminal(manager, device, created["task_id"])

    def fail_device(task: dict) -> list[dict]:
        """模拟设备侧业务错误。

        Args:
            task: 任务对象。
        """
        raise DeviceError("存储卡只读")

    monkeypatch.setattr(device, "list_files", fail_device)
    with pytest.raises(TaskError) as exc_info:
        manager.get_results(device, created["task_id"])
    assert exc_info.value.code == 42001
    assert exc_info.value.message == "存储卡只读"

    def fail_unreachable(task: dict) -> list[dict]:
        """模拟设备不可达。

        Args:
            task: 任务对象。
        """
        raise DeviceUnreachable("文件服务连不上")

    monkeypatch.setattr(device, "list_files", fail_unreachable)
    with pytest.raises(TaskError) as exc_info:
        manager.get_results(device, created["task_id"])
    assert exc_info.value.code == 50001
    assert exc_info.value.message == "文件服务连不上"

    monkeypatch.setattr(
        device,
        "list_files",
        lambda task: [
            {"name": "no-id.csv"},
            {"file_id": None, "name": "null-id.csv"},
            {"file_id": "  ", "name": "blank-id.csv"},
            {"file_id": "F-0001", "name": "ok.csv"},
        ],
    )
    results = manager.get_results(device, created["task_id"])
    assert results["file_ids"] == ["F-0001"]

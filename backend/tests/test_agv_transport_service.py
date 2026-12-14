"""AGV 转运服务测试：状态机、回调、取消与超时。"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import mongomock
import pytest

from app.agv.config import StationGroupConfig
from app.agv.registry import StationGroupRegistry
from app.agv.repository import AgvRobotStatusRepository, AgvTransportRepository
from app.agv.service import AgvRequestError, AgvTransportService, _as_utc
from app.agv.xinsong import TASK_ADD_PATH, TASK_DELETE_PATH, AgvSchedulerError, XinsongScheduler

GROUP = {
    "name": "测试工站群",
    "scheduler": {"vendor": "xinsong", "base_url": "http://127.0.0.1:9999"},
    "cargo_type": "mgz",
    "default_agv_serial": "1",
    "default_timeout_seconds": 600,
    "agvs": {"1": {"serial": "1", "robot_type": "10"}, "2": {"serial": "2", "robot_type": "20"}},
    "stations": {
        "nmr_2278": {"name": "核磁", "pick": {"point": 1001, "option_code": "1,1"}},
        "pi_2278": {"name": "PI", "agv_serial": "2", "pick": {"point": 636, "option_code": "2,2"}},
    },
}
START = datetime(2026, 12, 14, 8, 0, 0, tzinfo=timezone.utc)


class FakeScheduler(XinsongScheduler):
    """不连调度系统的客户端：记下请求，按预设返回成功或失败。"""

    def __init__(self, group_id: str, group: StationGroupConfig) -> None:
        """初始化假客户端。"""
        super().__init__(group_id, group)
        self.posts: list[tuple[str, dict]] = []
        self.error: str | None = None

    def _post(self, path: str, payload: dict) -> dict:
        """记下请求，预设了错误时抛出。"""
        if self.error:
            raise AgvSchedulerError(self.error)
        self.posts.append((path, payload))
        return {"ErrMsg": "", "Result": "true"}


@pytest.fixture
def harness():
    """提供内存库、假时钟与可控调度系统的转运服务。"""
    registry = StationGroupRegistry()
    registry.replace({"lab_a": StationGroupConfig.model_validate(GROUP)})
    database = mongomock.MongoClient()["agv_transport_test"]
    clock = {"now": START}
    schedulers: dict[str, FakeScheduler] = {}

    def factory(group_id: str, group: StationGroupConfig) -> FakeScheduler:
        """为工站群建一个假调度系统。"""
        schedulers[group_id] = FakeScheduler(group_id, group)
        return schedulers[group_id]

    service = AgvTransportService(
        AgvTransportRepository(database),
        AgvRobotStatusRepository(database),
        registry,
        scheduler_factory=factory,
        clock=lambda: clock["now"],
    )
    return SimpleNamespace(
        service=service,
        registry=registry,
        clock=clock,
        schedulers=schedulers,
        database=database,
    )


def _create(harness, **overrides) -> dict:
    """下发一次从核磁到 PI 的取料送达。"""
    params = {
        "group_id": "lab_a",
        "source_station": "nmr_2278",
        "target_station": "pi_2278",
        "sample_id": "S-001",
        "carrier_id": "C-001",
        "owner": "shared",
    }
    params.update(overrides)
    return harness.service.create_transport(**params)


def _callback(harness, action: str, **body) -> dict:
    """模拟调度系统的一次回调。"""
    return harness.service.handle_callback("lab_a", action, body)


def _serials(transport: dict) -> tuple[str, str]:
    """取出取料、放料两个子任务编号。"""
    return transport["legs"]["pick"]["task_serial"], transport["legs"]["drop"]["task_serial"]


def _status(harness, transport: dict) -> str:
    """读取转运在库里的最新状态。"""
    return harness.service.get_transport(transport["transport_id"])["status"]


def test_create_deliver_submits_pick_and_drop(harness) -> None:
    """创建转运即下发：两个子任务、状态为已受理，子任务编号能反查到转运。"""
    transport = _create(harness, ref={"run_id": "RUN-1", "node_id": "step-2"})

    assert transport["status"] == "SUBMITTED"
    assert transport["agv_serial"] == "1"
    assert transport["robot_type"] == "10"
    assert transport["ref"] == {"run_id": "RUN-1", "node_id": "step-2"}
    assert set(transport["legs"]) == {"pick", "drop"}
    assert all(leg["status"] == "ACTIVE" for leg in transport["legs"].values())
    assert _as_utc(transport["deadline_at"]) == START + timedelta(seconds=600)
    scheduler = harness.schedulers["lab_a"]
    path, payload = scheduler.posts[0]
    assert path == TASK_ADD_PATH
    assert [item["task_serial"] for item in payload["sub_task"]] == transport["task_serials"]
    assert payload["sub_task"][0]["target"] == 1001
    assert payload["sub_task"][1]["target"] == 636
    assert payload["sub_task"][0]["cargo_id"] == "C-001"
    assert harness.service.get_transport(transport["transport_id"])["status"] == "SUBMITTED"
    assert harness.service.list_transports(group_id="lab_a")[0]["transport_id"] == transport["transport_id"]


def test_full_callback_sequence_reaches_succeeded(harness) -> None:
    """到达、放行、比对、完成的回调依次把转运推进到成功。"""
    transport = _create(harness)
    pick, drop = _serials(transport)

    arrived = _callback(harness, "task_arrive_target", AGV_serial=1, target=1001, task_serial=pick)
    assert arrived == {
        "ErrMsg": "",
        "Result": "true",
        "data": {"AGV_serial": "1", "task_serial": pick},
    }
    assert _status(harness, transport) == "PICKING"

    released = _callback(harness, "robot_permiss_start_action", AGV_serial="1", task_serial=pick)
    assert released["Result"] == "true"
    assert released["data"]["option_code"] == "1,1"

    _callback(harness, "task_finish", AGV_serial="1", task_serial=pick, finish_type=1, walk_time_cost=1.5)
    assert _status(harness, transport) == "PICKED"

    _callback(harness, "task_arrive_target", AGV_serial="1", target=636, task_serial=drop)
    assert _status(harness, transport) == "DELIVERING"

    rfid = _callback(harness, "check_cargo_rfid", AGV_serial="1", task_serial=drop, u_load_pos="2")
    assert rfid["data"] == {"AGV_serial": "1", "task_serial": drop, "cargo_id": "C-001", "check_code": 1}

    _callback(harness, "task_finish", AGV_serial="1", task_serial=drop, finish_type=1)
    stored = harness.service.get_transport(transport["transport_id"])
    assert stored["status"] == "SUCCEEDED"
    assert stored["finished_at"] is not None
    assert [event["type"] for event in stored["events"]] == [
        "created",
        "submitted",
        "arrived",
        "release_granted",
        "leg_finished",
        "picked",
        "arrived",
        "rfid_checked",
        "leg_finished",
    ]
    assert stored["warnings"] == []


def test_manual_finish_succeeds_with_warning(harness) -> None:
    """人工强制完成算成功，但留下告警。"""
    transport = _create(harness)
    _pick, drop = _serials(transport)
    _callback(harness, "task_finish", AGV_serial="1", task_serial=drop, finish_type=2)

    stored = harness.service.get_transport(transport["transport_id"])
    assert stored["status"] == "SUCCEEDED"
    assert any("人工强制完成" in item for item in stored["warnings"])


def test_out_of_order_callbacks_do_not_break_state(harness) -> None:
    """完成先于到达、重复回调都不会把状态推错或覆盖。"""
    transport = _create(harness)
    pick, drop = _serials(transport)

    _callback(harness, "task_finish", AGV_serial="1", task_serial=pick, finish_type=1)
    assert _status(harness, transport) == "PICKED"
    _callback(harness, "task_arrive_target", AGV_serial="1", task_serial=pick)
    _callback(harness, "task_finish", AGV_serial="1", task_serial=pick, finish_type=1)
    assert _status(harness, transport) == "PICKED"

    _callback(harness, "task_finish", AGV_serial="1", task_serial=drop, finish_type=1)
    first = harness.service.get_transport(transport["transport_id"])["finished_at"]
    _callback(harness, "task_finish", AGV_serial="1", task_serial=drop, finish_type=1)
    stored = harness.service.get_transport(transport["transport_id"])
    assert stored["status"] == "SUCCEEDED"
    assert stored["finished_at"] == first


def test_rejected_submission_fails_transport(harness) -> None:
    """调度系统不受理时报 502，转运记录留作失败并带上原因。"""
    harness.schedulers["lab_a"] = FakeScheduler("lab_a", harness.registry.get("lab_a"))
    harness.schedulers["lab_a"].error = "点位不存在"
    # 让服务用上面这个预设了错误的客户端
    harness.service._schedulers["lab_a"] = harness.schedulers["lab_a"]

    with pytest.raises(AgvRequestError) as exc_info:
        _create(harness)
    assert harness.schedulers["lab_a"].posts == []

    assert exc_info.value.status_code == 502
    assert "点位不存在" in exc_info.value.message
    stored = harness.service.list_transports()[0]
    assert stored["status"] == "FAILED"
    assert stored["error"] == {"code": "SCHEDULER_REJECTED", "message": "调度系统没有受理任务：点位不存在"}


def test_cancel_waits_for_scheduler_confirm(harness) -> None:
    """已下发的转运取消后进入取消中，收到删除回调才是已取消；重复取消无副作用。"""
    transport = _create(harness)
    scheduler = harness.schedulers["lab_a"]
    pick, drop = _serials(transport)

    canceling = harness.service.cancel_transport(transport["transport_id"])

    assert canceling["status"] == "CANCELING"
    assert canceling["cancel_reason"] == "platform"
    assert scheduler.posts[-1][0] == TASK_DELETE_PATH
    assert [item["task_serial"] for item in scheduler.posts[-1][1]["sub_task"]] == [pick, drop]

    _callback(
        harness,
        "task_cancel",
        delete_task_count=2,
        sub_tasks=[{"AGV_serial": 1, "task_serial": pick}, {"AGV_serial": 1, "task_serial": drop}],
    )
    stored = harness.service.get_transport(transport["transport_id"])
    assert stored["status"] == "CANCELED"
    assert stored["error"]["code"] == "E-AGV-CANCELED"
    assert stored["legs"]["pick"]["status"] == "CANCELED"

    assert harness.service.cancel_transport(transport["transport_id"])["status"] == "CANCELED"
    assert len([path for path, _ in scheduler.posts if path == TASK_DELETE_PATH]) == 1


def test_external_cancel_after_pick_warns_about_cargo(harness) -> None:
    """取料完成后任务被调度系统侧删除：转运取消，并提示货物可能还在车上。"""
    transport = _create(harness)
    pick, drop = _serials(transport)
    _callback(harness, "task_finish", AGV_serial="1", task_serial=pick, finish_type=1)

    _callback(harness, "task_cancel", delete_task_count=1, sub_tasks=[{"AGV_serial": 1, "task_serial": drop}])

    stored = harness.service.get_transport(transport["transport_id"])
    assert stored["status"] == "CANCELED"
    assert stored["cancel_reason"] == "external"
    assert any("还在车上" in item for item in stored["warnings"])


def test_unknown_task_and_unknown_group(harness) -> None:
    """查不到的任务回调返回失败；不存在的工站群也返回失败。"""
    reply = _callback(harness, "task_finish", AGV_serial="1", task_serial="AGV-NOPE-P", finish_type=1)
    assert reply["Result"] == "false"
    assert "任务不存在" in reply["ErrMsg"]
    assert harness.service.handle_callback("nope", "task_finish", {})["Result"] == "false"
    # 没对接的回调照单收下，避免调度系统反复重试
    assert _callback(harness, "something_new", task_serial="")["Result"] == "true"


def test_robot_status_is_saved_and_shown_in_groups(harness) -> None:
    """小车上报的状态保存下来，并在工站群信息里带出。"""
    _callback(
        harness,
        "report_robot_status",
        AGV_serial="1",
        status=3,
        battery_info={"capacity_remain": "80"},
        x_position="1.5",
        y_position="2.5",
        ErrorData=["", ""],
    )

    groups = harness.service.describe_groups()
    agv = next(item for item in groups[0]["agvs"] if item["serial"] == "1")
    assert agv["status"]["status"] == 3
    assert agv["status"]["capacity_remain"] == "80"
    assert groups[0]["stations"][0]["device_key"] == "nmr_2278"
    assert groups[0]["stations"][0]["name"] == "核磁"
    assert groups[0]["stations"][0]["drop"] == groups[0]["stations"][0]["pick"]


def test_timeout_sweep_cancels_then_gives_up_without_confirm(harness) -> None:
    """到期后向调度系统请求删除并重试；一直等不到确认就按已取消处理。"""
    transport = _create(harness)
    scheduler = harness.schedulers["lab_a"]

    harness.clock["now"] = START + timedelta(seconds=601)
    assert harness.service.sweep_timeouts() == [transport["transport_id"]]
    stored = harness.service.get_transport(transport["transport_id"])
    assert stored["status"] == "CANCELING"
    assert stored["cancel_reason"] == "timeout"
    assert scheduler.posts[-1][0] == TASK_DELETE_PATH
    # 还没到重试间隔，不再发请求
    harness.clock["now"] = START + timedelta(seconds=610)
    assert harness.service.sweep_timeouts() == []
    assert len([1 for path, _ in scheduler.posts if path == TASK_DELETE_PATH]) == 1

    harness.clock["now"] = START + timedelta(seconds=640)
    harness.service.sweep_timeouts()
    assert len([1 for path, _ in scheduler.posts if path == TASK_DELETE_PATH]) == 2

    harness.clock["now"] = START + timedelta(seconds=601 + 301)
    harness.service.sweep_timeouts()
    stored = harness.service.get_transport(transport["transport_id"])
    assert stored["status"] == "CANCELED"
    assert any("按已取消处理" in item for item in stored["warnings"])


def test_cancel_failure_is_recorded_and_retried(harness) -> None:
    """请求删除失败时转运留在取消中，记下原因，下次扫描再试。"""
    transport = _create(harness)
    scheduler = harness.schedulers["lab_a"]
    harness.clock["now"] = START + timedelta(seconds=601)
    scheduler.error = "调度系统重启中"

    harness.service.sweep_timeouts()

    stored = harness.service.get_transport(transport["transport_id"])
    assert stored["status"] == "CANCELING"
    assert any(
        event["type"] == "cancel_failed" and "调度系统重启中" in event["message"]
        for event in stored["events"]
    )
    scheduler.error = None
    harness.clock["now"] = START + timedelta(seconds=640)
    harness.service.sweep_timeouts()
    assert scheduler.posts[-1][0] == TASK_DELETE_PATH


def test_interrupted_submission_is_failed_by_sweep(harness) -> None:
    """停在“已创建”状态太久的转运，说明下发被打断，扫描时标为失败。"""
    transport = _create(harness)
    with harness.service._lock:
        stored = harness.service.get_transport(transport["transport_id"])
        stored["status"] = "PENDING"
        stored["finished_at"] = None
        harness.service._repository.save(stored)

    harness.clock["now"] = START + timedelta(seconds=61)
    harness.service.sweep_timeouts()

    stored = harness.service.get_transport(transport["transport_id"])
    assert stored["status"] == "FAILED"
    assert stored["error"]["code"] == "SUBMIT_INTERRUPTED"


def test_request_validation(harness) -> None:
    """回待命点、同一工站、不在群里的工站、没有自带小车等都拦在下发之前，不留转运记录。"""
    with pytest.raises(AgvRequestError, match="空车移动"):
        _create(harness, action="return_home")
    with pytest.raises(AgvRequestError, match="同一个工站"):
        _create(harness, target_station="nmr_2278")
    with pytest.raises(AgvRequestError, match="不在工站群"):
        _create(harness, target_station="gpc_2278")
    with pytest.raises(AgvRequestError, match="工站群 nope 不存在") as missing:
        _create(harness, group_id="nope")
    assert missing.value.status_code == 404
    with pytest.raises(AgvRequestError, match="没有配置自带小车"):
        _create(harness, owner="source_station")
    with pytest.raises(AgvRequestError, match="不认识的 AGV 归属"):
        _create(harness, owner="nobody")
    with pytest.raises(AgvRequestError, match="超时时间"):
        _create(harness, timeout_seconds=0)
    with pytest.raises(AgvRequestError):
        harness.service.cancel_transport("AGV-NOPE")
    assert harness.service.list_transports() == []


def test_single_leg_actions(harness) -> None:
    """只取、只放各只有一个子任务，按归属取对应的小车，子任务完成即成功。"""
    pickup = _create(harness, action="pickup", target_station="", owner="shared")
    assert list(pickup["legs"]) == ["pick"]
    assert pickup["source_station"] == "nmr_2278" and pickup["target_station"] == "nmr_2278"
    _callback(harness, "task_finish", AGV_serial="1", task_serial=pickup["legs"]["pick"]["task_serial"], finish_type=1)
    assert _status(harness, pickup) == "SUCCEEDED"

    dropoff = _create(harness, action="dropoff", source_station="", owner="target_station")
    assert list(dropoff["legs"]) == ["drop"]
    assert dropoff["agv_serial"] == "2"
    _callback(
        harness,
        "task_arrive_target",
        AGV_serial="2",
        target=636,
        task_serial=dropoff["legs"]["drop"]["task_serial"],
    )
    assert _status(harness, dropoff) == "DELIVERING"
    _callback(harness, "task_finish", AGV_serial="2", task_serial=dropoff["legs"]["drop"]["task_serial"], finish_type=1)
    assert _status(harness, dropoff) == "SUCCEEDED"


def test_arrive_pre_reply_echoes_leg_points(harness) -> None:
    """预到达回调把各子任务的点位、料口、操作码回给调度系统。"""
    transport = _create(harness)

    reply = _callback(
        harness,
        "task_arrive_target_pre",
        AGV_serial="1",
        goal_action=2,
        pre_task_count=2,
        sub_task=[{"task_serial": transport["legs"]["pick"]["task_serial"]}],
    )

    assert reply["Result"] == "true"
    assert reply["data"]["pre_task_count"] == 2
    assert reply["data"]["sub_task"][0]["target"] == 1001
    assert reply["data"]["sub_task"][1]["target"] == 636


def test_callback_group_is_inferred(harness) -> None:
    """只配了一个工站群时，原始路径的回调能自动归到这个工站群。"""
    transport = _create(harness)
    assert harness.service.resolve_callback_group("task_finish", {}) == "lab_a"

    harness.registry.replace(
        {
            "lab_a": StationGroupConfig.model_validate(GROUP),
            "lab_b": StationGroupConfig.model_validate({**GROUP, "name": "B"}),
        }
    )
    assert harness.service.resolve_callback_group("task_finish", {"task_serial": transport["legs"]["pick"]["task_serial"]}) == "lab_a"
    assert harness.service.resolve_callback_group("report_robot_status", {"AGV_serial": "1"}) is None

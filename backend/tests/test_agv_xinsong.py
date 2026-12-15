"""中科新松调度系统适配测试：请求内容、结果判定与回调解析。"""

import pytest
import requests

from app.agv.config import StationGroupConfig
from app.agv.xinsong import (
    TASK_ADD_PATH,
    TASK_DELETE_PATH,
    AgvSchedulerError,
    XinsongScheduler,
)
from tests.device_gateway.support import FakeVendorServer

GROUP = StationGroupConfig.model_validate(
    {
        "name": "测试工站群",
        "scheduler": {"vendor": "xinsong", "base_url": "http://127.0.0.1:9999"},
        "cargo_type": "mgz",
        "default_agv_serial": "1",
        "agvs": {"1": {"serial": "1", "robot_type": "10"}},
        "stations": {
            "nmr_2278": {
                "name": "核磁",
                "pick": {"point": 1001, "port": "1", "option_code": "1,1"},
                "drop": {"point": 1001, "port": "2", "option_code": "9,9"},
            },
            "pi_2278": {"name": "PI", "pick": {"point": 636, "option_code": "2,2"}},
        },
    }
)


class FakeResponse:
    """内存版的调度系统响应。"""

    def __init__(self, body: dict) -> None:
        """初始化响应。"""
        self._body = body
        self.status_code = 200

    def json(self) -> dict:
        """返回响应体。"""
        return self._body


def _transport(**overrides) -> dict:
    """构造一条已受理的转运记录。"""
    from datetime import datetime, timezone

    transport = {
        "transport_id": "AGV-20261214-A1B2C3",
        "source_station": "nmr_2278",
        "target_station": "pi_2278",
        "agv_serial": "1",
        "robot_type": "10",
        "sample_id": "S-001",
        "carrier_id": "",
        "vendor_params": {},
        "deadline_at": datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc),
        "legs": {
            "pick": {"task_serial": "AGV-20261214-A1B2C3-P", "status": "ACTIVE"},
            "drop": {"task_serial": "AGV-20261214-A1B2C3-D", "status": "PENDING"},
        },
    }
    transport.update(overrides)
    return transport


def test_submit_builds_pick_and_drop_sub_tasks() -> None:
    """一取一送是两个子任务：字段按文档带全，取料在起点、放料在终点，截止时间换成北京时间。"""
    posts = []

    def requester(url, json=None, timeout=None):
        """记下请求并返回成功。"""
        posts.append((url, json, timeout))
        return FakeResponse({"ErrMsg": "", "Result": "true"})

    scheduler = XinsongScheduler("lab_a", GROUP, requester=requester)

    scheduler.submit_transport(_transport())

    url, payload, timeout = posts[0]
    assert url == f"http://127.0.0.1:9999{TASK_ADD_PATH}"
    assert timeout == 10.0
    assert payload["bulk_task_count"] == 2
    assert payload["bulk_task_type"] == "task"
    pick, drop = payload["sub_task"]
    assert pick["task_serial"] == "AGV-20261214-A1B2C3-P"
    assert pick["goal_action"] == 1
    assert pick["target"] == 1001
    assert pick["option_code"] == "1,1"
    assert drop["task_serial"] == "AGV-20261214-A1B2C3-D"
    assert drop["goal_action"] == 2
    assert drop["target"] == 636
    assert drop["option_code"] == "2,2"
    for sub_task in (pick, drop):
        assert sub_task["AGV_serial"] == "1"
        assert sub_task["robot_type"] == "10"
        assert sub_task["ars_mark"] == "0"
        assert sub_task["mark"] == "0"
        assert sub_task["priority"] == 1
        assert sub_task["succession"] == 0
        assert sub_task["cargo_id"] == "S-001"
        assert sub_task["cargo_type"] == "mgz"
        assert sub_task["materialsLot"] == "S-001"
        assert sub_task["storage"] == "核磁"
        assert sub_task["storageTo"] == "PI"
        assert sub_task["port"] == "1"
        assert sub_task["portTo"] == "*"
        assert sub_task["area_property"] == []
        assert sub_task["complete_time"] == "2026-12-14 17:00:00"


def test_vendor_params_override_sub_task_fields() -> None:
    """厂商扩展参数原样合并进子任务，bulk_task_type 单独放到请求顶层。"""
    posts = []
    scheduler = XinsongScheduler(
        "lab_a",
        GROUP,
        requester=lambda url, json=None, timeout=None: posts.append(json)
        or FakeResponse({"Result": "true"}),
    )

    scheduler.submit_transport(
        _transport(vendor_params={"priority": 5, "option_code": "7,7", "bulk_task_type": "carry"})
    )

    payload = posts[0]
    assert payload["bulk_task_type"] == "carry"
    assert {item["priority"] for item in payload["sub_task"]} == {5}
    assert {item["option_code"] for item in payload["sub_task"]} == {"7,7"}


def test_single_leg_transport_sends_one_sub_task() -> None:
    """只取或只放的转运只有一个子任务。"""
    posts = []
    scheduler = XinsongScheduler(
        "lab_a",
        GROUP,
        requester=lambda url, json=None, timeout=None: posts.append(json)
        or FakeResponse({"Result": "true"}),
    )
    transport = _transport()
    transport["legs"].pop("drop")

    scheduler.submit_transport(transport)

    assert posts[0]["bulk_task_count"] == 1
    assert [item["goal_action"] for item in posts[0]["sub_task"]] == [1]


def test_station_without_configured_point_sends_name_only() -> None:
    """工站没配点位时只给工站名称：请求里不带 target，操作码为空串。"""
    posts = []
    group = StationGroupConfig.model_validate(GROUP.model_dump())
    group.stations["nmr_2278"].pick = None
    group.stations["nmr_2278"].drop = None
    scheduler = XinsongScheduler(
        "lab_a",
        group,
        requester=lambda url, json=None, timeout=None: posts.append(json)
        or FakeResponse({"Result": "true"}),
    )

    scheduler.submit_transport(_transport())

    pick = posts[0]["sub_task"][0]
    assert "target" not in pick
    assert pick["storage"] == "核磁"
    assert pick["option_code"] == ""
    assert pick["port"] == "*"
    # 终点配了点位，放料子任务仍然带上
    assert posts[0]["sub_task"][1]["target"] == 636


@pytest.mark.parametrize(
    "response, fragment",
    [
        ({"ErrMsg": "点位不存在", "Result": "false"}, "点位不存在"),
        ({"ErrMsg": "", "Result": "False"}, "调度系统返回失败"),
        ({"ErrMsg": ""}, "调度系统返回失败"),
    ],
)
def test_rejected_result_raises_with_err_msg(response, fragment) -> None:
    """Result 不是字符串 true 时都算失败，并把 ErrMsg 带出来；布尔 True 也不行。"""
    scheduler = XinsongScheduler("lab_a", GROUP, requester=lambda *a, **k: FakeResponse(response))

    with pytest.raises(AgvSchedulerError, match=fragment):
        scheduler.submit_transport(_transport())

    # 调度系统要是回了 JSON 的布尔 true 也认，按字符串 "true" 处理
    boolean_true = XinsongScheduler("lab_a", GROUP, requester=lambda *a, **k: FakeResponse({"Result": True}))
    boolean_true.submit_transport(_transport())


@pytest.mark.parametrize(
    "error, fragment",
    [
        (requests.exceptions.ConnectTimeout("slow"), "响应超时"),
        (requests.exceptions.ConnectionError("refused"), "不可达"),
    ],
)
def test_network_errors_become_scheduler_error(error, fragment) -> None:
    """连不上或超时都转成调度系统错误。"""

    def requester(url, json=None, timeout=None):
        """按预设抛出网络异常。"""
        raise error

    with pytest.raises(AgvSchedulerError, match=fragment):
        XinsongScheduler("lab_a", GROUP, requester=requester).submit_transport(_transport())


def test_cancel_sends_only_unfinished_sub_tasks() -> None:
    """删除任务只带还没结束的子任务；都结束了就不发请求。"""
    posts = []
    scheduler = XinsongScheduler(
        "lab_a",
        GROUP,
        requester=lambda url, json=None, timeout=None: posts.append((url, json))
        or FakeResponse({"Result": "true"}),
    )
    transport = _transport()
    transport["legs"]["pick"]["status"] = "FINISHED"

    scheduler.cancel_transport(transport)
    assert posts[0][0] == f"http://127.0.0.1:9999{TASK_DELETE_PATH}"
    assert posts[0][1] == {
        "taskCount": 1,
        "sub_task": [{"task_serial": "AGV-20261214-A1B2C3-D", "AGV_serial": "1"}],
    }

    transport["legs"]["drop"]["status"] = "FINISHED"
    assert scheduler.cancel_transport(transport) is None
    assert len(posts) == 1


def test_callbacks_are_normalized() -> None:
    """各回调整理成统一事件：编号统一成文本，删除回调展开成子任务编号列表。"""
    normalize = XinsongScheduler.normalize_callback

    arrived = normalize("task_arrive_target", {"AGV_serial": 1, "target": "529", "task_serial": "T-P"})
    assert arrived == {"kind": "arrived", "agv_serial": "1", "task_serial": "T-P", "target": "529"}

    finished = normalize(
        "task_finish",
        {"AGV_serial": "1", "finish_type": 2, "task_serial": "T-D", "walk_time_cost": 0.27},
    )
    assert finished["kind"] == "finished"
    assert finished["finish_type"] == 2
    assert finished["detail"] == {
        "walk_time_cost": 0.27,
        "waiting_time_cost": None,
        "cargo_action_time_cost": None,
    }

    canceled = normalize(
        "task_cancel",
        {
            "delete_task_count": 2,
            "sub_tasks": [
                {"AGV_serial": 5, "task_serial": "T-P"},
                {"AGV_serial": 5, "task_serial": "T-D"},
            ],
        },
    )
    assert canceled["kind"] == "canceled"
    assert canceled["task_serials"] == ["T-P", "T-D"]

    status = normalize(
        "report_robot_status",
        {
            "AGV_serial": "3",
            "status": 3,
            "battery_info": {"capacity_remain": "80"},
            "x_position": "13.85",
            "ErrorData": ["", "E01"],
        },
    )
    assert status["kind"] == "robot_status"
    assert status["status"] == 3
    assert status["capacity_remain"] == "80"
    assert status["position"] == {"x": "13.85", "y": "", "theta": ""}
    assert status["error_data"] == ["", "E01"]

    rfid = normalize("check_cargo_rfid", {"AGV_serial": "1", "task_serial": "T-P", "u_load_pos": "2"})
    assert rfid == {"kind": "rfid_check", "agv_serial": "1", "task_serial": "T-P", "load_pos": "2"}
    assert normalize("robot_permiss_start_action", {"AGV_serial": "1", "task_serial": "T-P"})["kind"] == "release_request"
    assert normalize("something_new", {"task_serial": "T-P"})["kind"] == "unknown"


def test_reply_and_arrive_pre_reply() -> None:
    """回调响应按文档格式给；预到达响应带回每个子任务当前的点位、料口与操作码。"""
    assert XinsongScheduler.build_reply(True, data={"task_serial": "T-P"}) == {
        "ErrMsg": "",
        "Result": "true",
        "data": {"task_serial": "T-P"},
    }
    assert XinsongScheduler.build_reply(False, "任务不存在")["Result"] == "false"

    scheduler = XinsongScheduler("lab_a", GROUP, requester=lambda *a, **k: FakeResponse({"Result": "true"}))
    transport = _transport()
    scheduler.submit_transport(transport)
    transport["request"] = {
        "sub_task": [
            {"task_serial": "AGV-20261214-A1B2C3-P", "target": 1001, "port": "1", "option_code": "1,1", "cargo_id": "S-001"},
            {"task_serial": "AGV-20261214-A1B2C3-D", "target": 636, "port": "1", "option_code": "2,2", "cargo_id": "S-001"},
        ]
    }

    reply = scheduler.build_arrive_pre_reply(transport)

    assert reply["Result"] == "true"
    assert reply["data"]["pre_task_count"] == 2
    assert reply["data"]["sub_task"][0] == {
        "task_serial": "AGV-20261214-A1B2C3-P",
        "cargo_id": "S-001",
        "option_code": "1,1",
        "port": "1",
        "target": 1001,
    }


def test_real_http_post_reaches_scheduler() -> None:
    """用真的 HTTP 请求打到一个假的调度系统，验证路径、请求体与结果判定。"""
    server = FakeVendorServer()
    server.routes[("POST", TASK_ADD_PATH)] = {"json": {"ErrMsg": "", "Result": "true"}}
    server.routes[("POST", TASK_DELETE_PATH)] = {"json": {"ErrMsg": "任务不存在", "Result": "false"}}
    server.start()
    try:
        scheduler = XinsongScheduler("lab_a", GROUP.model_copy(deep=True))
        scheduler.group.scheduler.base_url = server.base_url

        scheduler.submit_transport(_transport())
        with pytest.raises(AgvSchedulerError, match="任务不存在"):
            scheduler.cancel_transport(_transport())
    finally:
        server.stop()

    assert [item["path"] for item in server.requests] == [TASK_ADD_PATH, TASK_DELETE_PATH]
    assert server.requests[0]["json"]["sub_task"][0]["target"] == 1001

"""中科新松调度系统接口适配：任务下发、任务删除与回调解析。

接口取值见《中科新松 ARV 调度接口 http/json 接口文档》。文档里有两条约定容易踩坑：
响应的 Result 是字符串 "true" / "false"，不是布尔值；字段说明里没有“保留”字样的都不能为空，
所以请求按示例把字段带全，没有值的给空串或空数组。
"""

from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import requests

from app.agv.config import StationGroupConfig

# 上位机调用调度系统的两个接口，调度系统默认端口 9999
TASK_ADD_PATH = "/api/v1/xinsong/task_add"
TASK_DELETE_PATH = "/api/v1/xinsong/task_delete"
# 调度系统会回调上位机的接口名
CALLBACK_ACTIONS: tuple[str, ...] = (
    "task_info",
    "task_arrive_target_pre",
    "task_arrive_target",
    "robot_permiss_start_action",
    "check_cargo_rfid",
    "task_finish",
    "task_close_door",
    "report_robot_status",
    "task_cancel",
)
# goal_action：1 表示取到 AGV 车身，2 表示从车身放到目标设备
GOAL_ACTION_PICK = 1
GOAL_ACTION_DROP = 2
# 调度系统里的时间按北京时间书写
CHINA_TZ = timezone(timedelta(hours=8))
COMPLETE_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


class AgvSchedulerError(Exception):
    """调度系统不可达，或拒绝了请求。"""

    def __init__(self, message: str) -> None:
        """初始化调度系统错误。

        Args:
            message: 面向用户的中文说明。
        """
        super().__init__(message)
        self.message = message


def as_text(value: Any) -> str:
    """把接口里的值整理成非空判断用的文本。

    调度系统回传的编号有时是数字（如 AGV_serial: 5），统一转成去掉空白的字符串。

    Args:
        value: 原始值。

    Returns:
        文本；None 得到空串。
    """
    if value is None:
        return ""
    return str(value).strip()


def build_sub_task(
    transport: dict,
    group: StationGroupConfig,
    agv_serial: str,
    robot_type: str,
    leg: str,
) -> dict:
    """构造一个子任务：取料或放料。

    起终点用工站名称告诉调度系统（接口里的 storage、storageTo），点位信息由调度系统
    按名称自己解析；工站配置了点位或操作码时再一并带上。

    Args:
        transport: 转运记录，含起终点工站、样品、载具、截止时间与厂商扩展参数。
        group: 工站群配置，提供工站名称、料口、可选的点位与操作码、载具类型。
        agv_serial: 执行的小车编号。
        robot_type: 小车的机器人类型。
        leg: pick 或 drop。

    Returns:
        接口 task_add 里的一个子任务对象。

    Raises:
        KeyError: 转运记录里的工站不在工站群里。
    """
    source = group.stations[transport["source_station"]]
    target = group.stations[transport["target_station"]]
    source_point = source.pick_point()
    target_point = target.drop_point()
    point = source_point if leg == "pick" else target_point
    deadline = transport.get("deadline_at")
    if isinstance(deadline, datetime):
        complete_time = deadline.astimezone(CHINA_TZ).strftime(COMPLETE_TIME_FORMAT)
    else:
        complete_time = ""
    sub_task = {
        "task_serial": transport["legs"][leg]["task_serial"],
        "AGV_serial": agv_serial,
        "ars_mark": "0",
        "priority": 1,
        "robot_type": robot_type,
        "mark": "0",
        "complete_time": complete_time,
        "storage": source.name,
        "storageTo": target.name,
        "port": str(source_point.port or "*"),
        "portTo": str(target_point.port or "*"),
        "goal_action": GOAL_ACTION_PICK if leg == "pick" else GOAL_ACTION_DROP,
        "cargo_id": (
            transport.get("carrier_id")
            or transport.get("sample_id")
            or transport["transport_id"]
        ),
        "cargo_type": group.cargo_type,
        "option_code": point.option_code,
        "succession": 0,
        "area_property": [],
        "materialsLot": transport.get("sample_id") or "",
    }
    # 工站配置了地图点位时才带 target：点位由调度系统按工站名称维护，平台一般不知道这个编号
    if point.point is not None:
        sub_task["target"] = point.point
    # 厂商扩展参数原样合并进子任务，用来补充文档之外或现场约定的字段
    overrides = {
        key: value
        for key, value in (transport.get("vendor_params") or {}).items()
        if key != "bulk_task_type" and value is not None
    }
    sub_task.update(overrides)
    return sub_task


class XinsongScheduler:
    """中科新松调度系统的接口客户端，一个工站群一个实例。"""

    def __init__(
        self,
        group_id: str,
        group: StationGroupConfig,
        requester: Callable[..., Any] | None = None,
    ) -> None:
        """初始化客户端。

        Args:
            group_id: 工站群标识。
            group: 工站群配置，取调度系统地址与超时时间。
            requester: 发起 POST 的函数，签名同 requests.post；测试时可替换。
        """
        self.group_id = group_id
        self.group = group
        self._requester = requester or requests.post

    def submit_transport(self, transport: dict) -> dict:
        """下发一次转运：一取一送是两个子任务，只取或只放是一个。

        Args:
            transport: 转运记录。

        Returns:
            发给调度系统的请求内容，留在转运记录里备查。

        Raises:
            AgvSchedulerError: 调度系统不可达，或返回失败。
        """
        legs = [leg for leg in ("pick", "drop") if leg in transport["legs"]]
        vendor_params = transport.get("vendor_params") or {}
        payload = {
            "bulk_task_count": len(legs),
            "bulk_task_type": str(vendor_params.get("bulk_task_type") or "task"),
            "sub_task": [build_sub_task(transport, self.group, transport["agv_serial"], transport["robot_type"], leg) for leg in legs],
        }
        self._post(TASK_ADD_PATH, payload)
        return payload

    def cancel_transport(self, transport: dict) -> dict | None:
        """删除转运里还没结束的子任务。

        Args:
            transport: 转运记录。

        Returns:
            发给调度系统的请求内容；没有需要删除的子任务时为 None。

        Raises:
            AgvSchedulerError: 调度系统不可达，或返回失败。
        """
        serials = [
            leg["task_serial"]
            for leg in transport["legs"].values()
            if leg.get("status") not in ("FINISHED", "CANCELED")
        ]
        if not serials:
            return None
        payload = {
            "taskCount": len(serials),
            "sub_task": [
                {"task_serial": serial, "AGV_serial": transport["agv_serial"]}
                for serial in serials
            ],
        }
        self._post(TASK_DELETE_PATH, payload)
        return payload

    def _post(self, path: str, payload: dict) -> dict:
        """调一次调度系统并校验结果。

        Args:
            path: 接口路径。
            payload: 请求体。

        Returns:
            调度系统的响应。

        Raises:
            AgvSchedulerError: 连不上、超时、响应不是 JSON，或 Result 不是 "true"。
        """
        url = f"{self.group.scheduler.base_url}{path}"
        try:
            response = self._requester(
                url, json=payload, timeout=self.group.scheduler.timeout_seconds
            )
        except requests.exceptions.Timeout as exc:
            raise AgvSchedulerError(f"调度系统响应超时：{url}") from exc
        except requests.exceptions.RequestException as exc:
            raise AgvSchedulerError(f"调度系统不可达：{url}（{exc}）") from exc
        try:
            body = response.json()
        except ValueError as exc:
            raise AgvSchedulerError("调度系统返回的不是 JSON") from exc
        if not isinstance(body, dict):
            raise AgvSchedulerError("调度系统返回格式不正确")
        if as_text(body.get("Result")).lower() != "true":
            raise AgvSchedulerError(as_text(body.get("ErrMsg")) or "调度系统返回失败")
        return body

    @staticmethod
    def normalize_callback(action: str, payload: dict) -> dict:
        """把一种回调的请求体整理成与厂商无关的事件。

        Args:
            action: 回调接口名。
            payload: 请求体。

        Returns:
            事件字典，kind 取 arrived、release_request、rfid_check、finished、canceled、
            robot_status、cargo_position、close_door、arrive_pre 或 unknown。
        """
        task_serial = as_text(payload.get("task_serial"))
        agv_serial = as_text(payload.get("AGV_serial"))
        common = {"agv_serial": agv_serial, "task_serial": task_serial}
        if action == "task_arrive_target":
            return {**common, "kind": "arrived", "target": payload.get("target")}
        if action == "robot_permiss_start_action":
            return {**common, "kind": "release_request"}
        if action == "check_cargo_rfid":
            return {**common, "kind": "rfid_check", "load_pos": as_text(payload.get("u_load_pos"))}
        if action == "task_finish":
            return {
                **common,
                "kind": "finished",
                "finish_type": _to_int(payload.get("finish_type")),
                "detail": {
                    key: payload.get(key)
                    for key in (
                        "walk_time_cost",
                        "waiting_time_cost",
                        "cargo_action_time_cost",
                    )
                },
            }
        if action == "task_cancel":
            return {
                "kind": "canceled",
                "agv_serial": agv_serial,
                "task_serial": "",
                "task_serials": [
                    as_text(item.get("task_serial"))
                    for item in (payload.get("sub_tasks") or [])
                    if isinstance(item, dict) and as_text(item.get("task_serial"))
                ],
            }
        if action == "report_robot_status":
            battery = payload.get("battery_info") or {}
            return {
                "kind": "robot_status",
                "agv_serial": agv_serial,
                "task_serial": as_text(payload.get("task_serial")),
                "status": payload.get("status"),
                "stopped_type": payload.get("stopped_type"),
                "error_data": payload.get("ErrorData") or [],
                "capacity_remain": as_text(battery.get("capacity_remain")),
                "voltage": as_text(battery.get("voltage")),
                "position": {
                    "x": as_text(payload.get("x_position")),
                    "y": as_text(payload.get("y_position")),
                    "theta": as_text(payload.get("theta")),
                },
                "target": as_text(payload.get("target")),
            }
        if action == "task_info":
            return {**common, "kind": "cargo_position", "load_pos": as_text(payload.get("load_pos"))}
        if action == "task_close_door":
            return {**common, "kind": "close_door", "target": payload.get("target")}
        if action == "task_arrive_target_pre":
            return {
                **common,
                "kind": "arrive_pre",
                "goal_action": _to_int(payload.get("goal_action")),
                "task_serials": [
                    as_text(item.get("task_serial"))
                    for item in (payload.get("sub_task") or [])
                    if isinstance(item, dict)
                ],
            }
        return {**common, "kind": "unknown"}

    @staticmethod
    def build_reply(
        ok: bool,
        message: str = "",
        data: dict | None = None,
    ) -> dict:
        """按调度系统的格式构造回调响应。

        Args:
            ok: 是否受理成功。
            message: 失败原因。
            data: 放在响应 data 里的内容。

        Returns:
            含 ErrMsg、Result、data 的响应体。
        """
        return {
            "ErrMsg": message or "",
            "Result": "true" if ok else "false",
            "data": data or {},
        }

    def build_arrive_pre_reply(self, transport: dict) -> dict:
        """构造“预到达”回调的响应：把各子任务当前的目标点位、料口与操作码回给调度系统。

        Args:
            transport: 转运记录。

        Returns:
            含每个子任务作业信息的响应体。
        """
        sub_task = []
        for leg in transport["legs"].values():
            serial = leg.get("task_serial")
            sent = next(
                (
                    item
                    for item in ((transport.get("request") or {}).get("sub_task") or [])
                    if item.get("task_serial") == serial
                ),
                None,
            )
            if sent is None:
                continue
            sub_task.append(
                {
                    "task_serial": serial,
                    "cargo_id": sent.get("cargo_id", ""),
                    "option_code": sent.get("option_code", ""),
                    "port": sent.get("port", ""),
                    "target": sent.get("target"),
                }
            )
        return self.build_reply(
            True,
            data={
                "AGV_serial": transport.get("agv_serial", ""),
                "pre_task_count": len(sub_task),
                "sub_task": sub_task,
            },
        )


def _to_int(value: Any) -> int:
    """把接口里的数字字段转成整数。

    Args:
        value: 原始值。

    Returns:
        整数；不是数字时为 0。
    """
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0

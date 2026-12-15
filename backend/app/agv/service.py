"""AGV 转运服务：创建转运、接收调度系统回调、推进状态与超时处理。

一次转运对应调度系统里的一到两个子任务（取料、放料），调度系统通过回调告知到达、完成、取消。
状态以子任务的状态为准推导，回调先后顺序颠倒也不会把状态推错。
"""

import logging
import threading
from datetime import datetime, timedelta, timezone
from secrets import token_hex
from typing import Any, Callable

from app.agv.config import (
    AGV_OWNERS,
    StationGroupConfig,
    StationGroupConfigError,
)
from app.agv.registry import StationGroupRegistry
from app.agv.repository import AgvRobotStatusRepository, AgvTransportRepository
from app.agv.xinsong import CHINA_TZ, AgvSchedulerError, XinsongScheduler, as_text

logger = logging.getLogger(__name__)

# 转运状态
STATUS_PENDING = "PENDING"  # 已创建，还没下发给调度系统
STATUS_SUBMITTED = "SUBMITTED"  # 调度系统已受理
STATUS_PICKING = "PICKING"  # 小车已到取料点
STATUS_PICKED = "PICKED"  # 已取料，前往终点
STATUS_DELIVERING = "DELIVERING"  # 小车已到放料点
STATUS_CANCELING = "CANCELING"  # 已请求删除任务，等调度系统确认
STATUS_SUCCEEDED = "SUCCEEDED"
STATUS_FAILED = "FAILED"
STATUS_CANCELED = "CANCELED"
ACTIVE_STATUSES: tuple[str, ...] = (
    STATUS_PENDING,
    STATUS_SUBMITTED,
    STATUS_PICKING,
    STATUS_PICKED,
    STATUS_DELIVERING,
    STATUS_CANCELING,
)
TERMINAL_STATUSES: tuple[str, ...] = (STATUS_SUCCEEDED, STATUS_FAILED, STATUS_CANCELED)

# 子任务状态
LEG_PENDING = "PENDING"
LEG_ACTIVE = "ACTIVE"
LEG_ARRIVED = "ARRIVED"
LEG_FINISHED = "FINISHED"
LEG_CANCELED = "CANCELED"

# 已对接的转运动作；return_home 需要空车移动接口，新松接口文档里没有
SUPPORTED_ACTIONS: tuple[str, ...] = ("deliver", "pickup", "dropoff")
MAX_TIMEOUT_SECONDS = 604800
# 已请求删除后，隔多久再向调度系统重发一次删除请求
CANCEL_RETRY_SECONDS = 30.0
# 已请求删除后，等调度系统确认的最长时间，超过按已取消处理并留下告警
CANCEL_GRACE_SECONDS = 300.0
# 停在“已创建”状态超过这个时间，说明下发过程被打断，扫描时标为失败
PENDING_STUCK_SECONDS = 60.0


class AgvRequestError(Exception):
    """创建或取消转运的请求不合法，或调度系统没有受理。"""

    def __init__(self, message: str, status_code: int = 400) -> None:
        """初始化请求错误。

        Args:
            message: 面向用户的中文说明。
            status_code: 对应的 HTTP 状态码。
        """
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class AgvTransportService:
    """AGV 转运：把“从 A 工站送到 B 工站”变成调度系统任务，并跟踪到结束。"""

    def __init__(
        self,
        repository: AgvTransportRepository,
        robot_status_repository: AgvRobotStatusRepository,
        registry: StationGroupRegistry,
        scheduler_factory: Callable[[str, StationGroupConfig], Any] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        """初始化转运服务。

        Args:
            repository: 转运记录仓储。
            robot_status_repository: 小车状态仓储。
            registry: 工站群配置表。
            scheduler_factory: 按工站群构造调度系统客户端的函数，测试时可替换。
            clock: 返回当前时间的函数，测试时可替换。
        """
        self._repository = repository
        self._robots = robot_status_repository
        self._registry = registry
        self._scheduler_factory = scheduler_factory or XinsongScheduler
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._lock = threading.RLock()
        self._schedulers: dict[str, Any] = {}

    # ---------- 查询 ----------

    def get_transport(self, transport_id: str) -> dict | None:
        """读取一条转运记录。

        Args:
            transport_id: 转运编号。

        Returns:
            转运记录；不存在时为 None。
        """
        return self._repository.get(transport_id)

    def list_transports(
        self,
        group_id: str | None = None,
        status: str | None = None,
        limit: int = 50,
    ) -> list[dict]:
        """列出转运记录。

        Args:
            group_id: 按工站群过滤。
            status: 按状态过滤。
            limit: 最多返回的条数。

        Returns:
            转运记录列表。
        """
        return self._repository.list(group_id=group_id, status=status, limit=limit)

    def describe_groups(self) -> list[dict]:
        """把工站群配置整理给前端：工站、取送点、小车与它们的实时状态。

        Returns:
            工站群列表。
        """
        robots = {
            (item.get("group_id"), item.get("agv_serial")): item
            for item in self._robots.list()
        }
        groups = []
        for group_id, group in self._registry.list().items():
            stations = []
            for device_key, station in group.stations.items():
                device = _lookup_device(device_key)
                stations.append(
                    {
                        "device_key": device_key,
                        # 调度系统里登记的工站名称，下发转运时用它
                        "name": station.name,
                        # 平台里的设备名与分类，仅供界面显示
                        "device_name": getattr(device, "name", "") or "",
                        "category": getattr(device, "category", "") or "",
                        "location": getattr(device, "location", "") or "",
                        "device_kind": (
                            "smartaccess" if device_key.startswith("smartaccess:") else "api"
                        ),
                        "exists": device is not None,
                        "agv_serial": station.agv_serial,
                        "pick": station.pick_point().model_dump(),
                        "drop": station.drop_point().model_dump(),
                    }
                )
            agvs = [
                {
                    "serial": agv.serial,
                    "name": agv.name or agv.serial,
                    "robot_type": agv.robot_type,
                    "status": robots.get((group_id, agv.serial)),
                }
                for agv in group.agvs.values()
            ]
            groups.append(
                {
                    "group_id": group_id,
                    "name": group.name or group_id,
                    "description": group.description,
                    "vendor": group.scheduler.vendor,
                    "cargo_type": group.cargo_type,
                    "default_agv_serial": group.default_agv_serial,
                    "default_timeout_seconds": group.default_timeout_seconds,
                    "stations": stations,
                    "agvs": agvs,
                }
            )
        return groups

    # ---------- 创建与取消 ----------

    def create_transport(
        self,
        *,
        group_id: str,
        source_station: str = "",
        target_station: str = "",
        action: str = "deliver",
        owner: str = "source_station",
        sample_id: str = "",
        carrier_id: str = "",
        timeout_seconds: int | None = None,
        ref: dict | None = None,
        vendor_params: dict | None = None,
        created_by: str = "",
    ) -> dict:
        """创建并下发一次转运。

        Args:
            group_id: 工站群标识。
            source_station: 起点工站的设备标识，取料时必填。
            target_station: 终点工站的设备标识，放料时必填。
            action: deliver 取料并送达、pickup 仅取料、dropoff 仅放料。
            owner: AGV 归属，source_station、target_station 或 shared。
            sample_id: 样品编号，对应接口里的 materialsLot。
            carrier_id: 载具编号，对应接口里的 cargo_id。
            timeout_seconds: 最长等待秒数，不填取工站群的默认值。
            ref: 发起方给的关联信息，如父图运行号与节点 ID。
            vendor_params: 合并进每个子任务的厂商扩展参数。
            created_by: 发起人。

        Returns:
            已受理的转运记录。

        Raises:
            AgvRequestError: 参数不合法，或调度系统没有受理。
        """
        group = self._registry.get(group_id)
        if group is None:
            raise AgvRequestError(f"工站群 {group_id} 不存在", status_code=404)
        action = str(action or "deliver").strip()
        if action not in SUPPORTED_ACTIONS:
            raise AgvRequestError(
                f"不支持的转运动作：{action or '（空）'}，目前支持 {', '.join(SUPPORTED_ACTIONS)}"
                "；回待命点需要空车移动接口，调度系统接口文档里没有"
            )
        need_source = action in ("deliver", "pickup")
        need_target = action in ("deliver", "dropoff")
        source = str(source_station or "").strip()
        target = str(target_station or "").strip()
        if need_source and source not in group.stations:
            raise AgvRequestError(f"工站 {source or '（空）'} 不在工站群 {group_id} 里")
        if need_target and target not in group.stations:
            raise AgvRequestError(f"工站 {target or '（空）'} 不在工站群 {group_id} 里")
        if need_source and need_target and source == target:
            raise AgvRequestError("起点与终点不能是同一个工站")
        # 只取或只放时没有用到的那一侧按另一侧填，子任务里的设备描述才完整
        source = source if need_source else target
        target = target if need_target else source
        if owner not in AGV_OWNERS:
            raise AgvRequestError(f"不认识的 AGV 归属：{owner or '（空）'}")
        try:
            agv = group.resolve_agv(owner, source, target)
        except StationGroupConfigError as exc:
            raise AgvRequestError(str(exc)) from exc
        timeout = (
            int(timeout_seconds)
            if timeout_seconds is not None
            else group.default_timeout_seconds
        )
        if not 1 <= timeout <= MAX_TIMEOUT_SECONDS:
            raise AgvRequestError(
                f"超时时间需在 1 到 {MAX_TIMEOUT_SECONDS} 秒之间"
            )

        now = self._clock()
        transport_id = f"AGV-{now.astimezone(CHINA_TZ).strftime('%Y%m%d')}-{token_hex(3).upper()}"
        leg_names = ["pick", "drop"] if action == "deliver" else (["pick"] if action == "pickup" else ["drop"])
        legs = {
            name: {
                "task_serial": f"{transport_id}-{'P' if name == 'pick' else 'D'}",
                "status": LEG_PENDING,
                "arrived_at": None,
                "finished_at": None,
                "finish_type": None,
            }
            for name in leg_names
        }
        transport = {
            "transport_id": transport_id,
            "group_id": group_id,
            "vendor": group.scheduler.vendor,
            "action": action,
            "owner": owner,
            "source_station": source,
            "target_station": target,
            "source_name": self._station_name(group, source),
            "target_name": self._station_name(group, target),
            "agv_serial": agv.serial,
            "robot_type": agv.robot_type,
            "sample_id": str(sample_id or "").strip(),
            "carrier_id": str(carrier_id or "").strip(),
            "ref": dict(ref or {}),
            "vendor_params": dict(vendor_params or {}),
            "timeout_seconds": timeout,
            "deadline_at": now + timedelta(seconds=timeout),
            "status": STATUS_PENDING,
            "legs": legs,
            "task_serials": [leg["task_serial"] for leg in legs.values()],
            "request": None,
            "cancel_reason": "",
            "cancel_requested_at": None,
            "cancel_last_attempt_at": None,
            "error": None,
            "warnings": [],
            "events": [],
            "created_by": created_by,
            "created_at": now,
            "updated_at": now,
            "finished_at": None,
        }
        self._append_event(transport, "created", f"创建转运：{source} → {target}，执行小车 {agv.serial}")
        self._repository.insert(transport)

        # 下发过程不占着状态锁：调度系统可能在请求返回前就发来回调
        scheduler = self._scheduler_for(group_id, group)
        try:
            payload = scheduler.submit_transport(transport)
        except AgvSchedulerError as exc:
            with self._lock:
                stored = self._repository.get(transport_id) or transport
                self._fail(stored, "SCHEDULER_REJECTED", f"调度系统没有受理任务：{exc.message}")
                self._save(stored)
            raise AgvRequestError(
                f"调度系统没有受理任务：{exc.message}", status_code=502
            ) from exc
        with self._lock:
            stored = self._repository.get(transport_id) or transport
            stored["request"] = payload
            for leg in stored["legs"].values():
                if leg["status"] == LEG_PENDING:
                    leg["status"] = LEG_ACTIVE
            self._append_event(stored, "submitted", "调度系统已受理任务")
            stored["status"] = self._status_from_legs(stored)
            if stored["status"] in TERMINAL_STATUSES and stored.get("finished_at") is None:
                stored["finished_at"] = self._clock()
            self._save(stored)
            return stored

    def cancel_transport(self, transport_id: str, reason: str = "platform") -> dict:
        """取消一次转运：还没下发时直接取消，已下发的向调度系统请求删除任务。

        Args:
            transport_id: 转运编号。
            reason: 取消原因，platform 或 timeout。

        Returns:
            取消后的转运记录。

        Raises:
            AgvRequestError: 转运不存在。
        """
        with self._lock:
            transport = self._repository.get(transport_id)
        if transport is None:
            raise AgvRequestError(f"转运 {transport_id} 不存在", status_code=404)
        if transport["status"] in TERMINAL_STATUSES:
            return transport
        group = self._registry.get(transport["group_id"])
        scheduler = self._scheduler_for(transport["group_id"], group) if group else None
        with self._lock:
            transport = self._repository.get(transport_id) or transport
            if transport["status"] in TERMINAL_STATUSES:
                return transport
            if transport["status"] == STATUS_PENDING:
                transport.update(
                    status=STATUS_CANCELED,
                    cancel_reason=reason,
                    error={"code": "E-AGV-CANCELED", "message": "任务在下发前被取消"},
                    finished_at=self._clock(),
                )
                self._append_event(transport, "canceled", "任务在下发前被取消")
                self._save(transport)
                return transport
            transport["status"] = STATUS_CANCELING
            transport["cancel_reason"] = transport.get("cancel_reason") or reason
            transport["cancel_requested_at"] = self._clock()
            transport["cancel_last_attempt_at"] = transport["cancel_requested_at"]
            self._append_event(transport, "cancel_requested", _cancel_message(reason))
            self._save(transport)
            snapshot = dict(transport)
        if scheduler is not None:
            self._request_delete(scheduler, snapshot)
        with self._lock:
            return self._repository.get(transport_id) or snapshot

    # ---------- 调度系统回调 ----------

    def resolve_callback_group(self, action: str, payload: dict) -> str | None:
        """回调地址里没带工站群时，推断这次回调属于哪个工站群。

        只配了一个工站群时就是它；配了多个时按任务编号反查，查不到返回 None。

        Args:
            action: 回调接口名。
            payload: 请求体。

        Returns:
            工站群标识；无法确定时为 None。
        """
        groups = self._registry.list()
        if len(groups) == 1:
            return next(iter(groups))
        serial = as_text((payload or {}).get("task_serial"))
        if serial:
            transport = self._repository.find_by_task_serial(serial)
            if transport is not None:
                return transport["group_id"]
        return None

    def handle_callback(self, group_id: str, action: str, payload: dict) -> dict:
        """处理调度系统的一次回调。

        Args:
            group_id: 回调地址里的工站群标识。
            action: 回调接口名。
            payload: 请求体。

        Returns:
            按调度系统格式的响应体。
        """
        group = self._registry.get(group_id)
        if group is None:
            return XinsongScheduler.build_reply(False, f"工站群 {group_id} 不存在")
        scheduler = self._scheduler_for(group_id, group)
        event = scheduler.normalize_callback(action, payload or {})
        kind = event.get("kind")
        logger.info("工站群 %s 收到调度系统回调 %s：%s", group_id, action, event)
        if kind == "robot_status":
            self._save_robot_status(group_id, event)
            return XinsongScheduler.build_reply(True)
        if kind == "canceled":
            return self._apply_cancel(event)
        if kind == "unknown":
            # 没对接的回调先照单收下，不让调度系统因为等不到成功响应而重试
            return XinsongScheduler.build_reply(True)
        serial = as_text(event.get("task_serial"))
        if kind == "arrive_pre" and not serial:
            # 预到达回调的任务编号在子任务列表里，取第一个来定位转运
            serials = event.get("task_serials") or []
            serial = as_text(serials[0]) if serials else ""
        with self._lock:
            transport = self._repository.find_by_task_serial(serial)
        if transport is None:
            return XinsongScheduler.build_reply(
                False,
                f"任务不存在：{serial or '（空）'}",
                {"AGV_serial": event.get("agv_serial", ""), "task_serial": serial},
            )
        with self._lock:
            # 回调可能并发到达，进锁后重新读一次再改
            transport = self._repository.get(transport["transport_id"]) or transport
            return self._apply_task_event(scheduler, transport, kind, event, serial)

    def _apply_task_event(
        self,
        scheduler: Any,
        transport: dict,
        kind: str,
        event: dict,
        serial: str,
    ) -> dict:
        """对一条转运应用与子任务相关的回调，调用方已持有状态锁。

        Args:
            scheduler: 该工站群的调度系统客户端。
            transport: 转运记录。
            kind: 事件类型。
            event: 事件内容。
            serial: 回调里的子任务编号。

        Returns:
            按调度系统格式的响应体。
        """
        data = {"AGV_serial": event.get("agv_serial") or transport["agv_serial"], "task_serial": serial}
        terminal = transport["status"] in TERMINAL_STATUSES
        if kind == "arrived":
            if not terminal:
                self._mark_arrived(transport, serial)
            self._save(transport)
            return XinsongScheduler.build_reply(True, data=data)
        if kind == "release_request":
            # 现阶段固定放行；工站需要先开门、定位后再作业时，在这里等工站就绪
            self._append_event(transport, "release_granted", f"调度系统请求放行，已放行（子任务 {serial}）")
            self._save(transport)
            leg_name = self._leg_name(transport, serial)
            return XinsongScheduler.build_reply(
                True, data={**data, "option_code": self._leg_option_code(transport, leg_name)}
            )
        if kind == "rfid_check":
            expected = transport.get("carrier_id") or transport.get("sample_id") or transport["transport_id"]
            self._append_event(transport, "rfid_checked", f"货物比对：按 {expected} 比对通过")
            self._save(transport)
            return XinsongScheduler.build_reply(
                True, data={**data, "cargo_id": expected, "check_code": 1}
            )
        if kind == "finished":
            if not terminal:
                self._mark_finished(transport, serial, int(event.get("finish_type") or 0))
            self._save(transport)
            return XinsongScheduler.build_reply(True, data=data)
        if kind == "arrive_pre":
            self._append_event(transport, kind, f"调度系统回调预到达（子任务 {serial}）")
            self._save(transport)
            return scheduler.build_arrive_pre_reply(transport)
        self._append_event(transport, kind, f"调度系统回调 {kind}（子任务 {serial}）")
        self._save(transport)
        return XinsongScheduler.build_reply(True, data=data)

    def _apply_cancel(self, event: dict) -> dict:
        """处理“任务被删除”回调：把涉及的转运标为已取消。

        Args:
            event: 事件内容，task_serials 是被删除的子任务编号。

        Returns:
            按调度系统格式的响应体。
        """
        serials = [item for item in event.get("task_serials") or [] if item]
        if not serials and event.get("task_serial"):
            serials = [event["task_serial"]]
        for serial in serials:
            with self._lock:
                transport = self._repository.find_by_task_serial(serial)
            if transport is None:
                logger.warning("调度系统删除了未知的任务：%s", serial)
                continue
            with self._lock:
                transport = self._repository.get(transport["transport_id"]) or transport
                if transport["status"] in TERMINAL_STATUSES:
                    self._append_event(transport, "cancel_ignored", f"转运已结束，忽略删除通知（子任务 {serial}）")
                    self._save(transport)
                    continue
                leg_name = self._leg_name(transport, serial)
                leg = transport["legs"].get(leg_name or "")
                if leg is not None and leg.get("status") not in (LEG_FINISHED,):
                    leg["status"] = LEG_CANCELED
                reason = transport.get("cancel_reason") or "external"
                picked = (transport["legs"].get("pick") or {}).get("status") == LEG_FINISHED
                transport.update(
                    status=STATUS_CANCELED,
                    cancel_reason=reason,
                    error={
                        "code": "E-AGV-CANCELED",
                        "message": _cancel_message(reason),
                    },
                    finished_at=self._clock(),
                )
                if picked and leg_name == "drop":
                    transport["warnings"].append("取消时货物可能还在车上，请到现场确认")
                self._append_event(
                    transport, "canceled", f"调度系统已删除任务（{_cancel_message(reason)}）"
                )
                self._save(transport)
        return XinsongScheduler.build_reply(True)

    # ---------- 超时扫描 ----------

    def sweep_timeouts(self) -> list[str]:
        """扫描未结束的转运：到期的请求删除任务，删除请求长时间没确认的按已取消处理。

        Returns:
            本次因超时发起取消的转运编号。
        """
        now = self._clock()
        timed_out: list[str] = []
        for record in self._repository.list_active():
            with self._lock:
                transport = self._repository.get(record["transport_id"])
                if transport is None or transport["status"] not in ACTIVE_STATUSES:
                    continue
                created_at = _as_utc(transport.get("created_at"))
                if transport["status"] == STATUS_PENDING:
                    if (now - created_at).total_seconds() >= PENDING_STUCK_SECONDS:
                        self._fail(transport, "SUBMIT_INTERRUPTED", "下发过程被中断，任务没有交给调度系统")
                        self._save(transport)
                    continue
                if transport["status"] == STATUS_CANCELING:
                    requested = _as_utc(transport.get("cancel_requested_at")) or created_at
                    waited = (now - requested).total_seconds()
                    if waited >= CANCEL_GRACE_SECONDS:
                        transport["status"] = STATUS_CANCELED
                        transport["finished_at"] = now
                        transport["warnings"].append(
                            f"等待调度系统确认删除超过 {int(CANCEL_GRACE_SECONDS)} 秒，按已取消处理"
                        )
                        self._append_event(transport, "canceled", "调度系统迟迟没有确认删除，按已取消处理")
                        self._save(transport)
                        continue
                    last = _as_utc(transport.get("cancel_last_attempt_at")) or requested
                    if (now - last).total_seconds() < CANCEL_RETRY_SECONDS:
                        continue
                    transport["cancel_last_attempt_at"] = now
                    self._save(transport)
                    snapshot = dict(transport)
                else:
                    deadline = _as_utc(transport.get("deadline_at"))
                    if deadline is None or now < deadline:
                        continue
                    transport["status"] = STATUS_CANCELING
                    transport["cancel_reason"] = "timeout"
                    transport["cancel_requested_at"] = now
                    transport["cancel_last_attempt_at"] = now
                    transport["warnings"].append(
                        f"转运超过 {transport.get('timeout_seconds')} 秒没有完成"
                    )
                    self._append_event(transport, "timeout", "转运超时，向调度系统请求删除任务")
                    self._save(transport)
                    snapshot = dict(transport)
                    timed_out.append(transport["transport_id"])
            group = self._registry.get(transport["group_id"])
            scheduler = self._scheduler_for(transport["group_id"], group) if group else None
            if scheduler is not None:
                self._request_delete(scheduler, snapshot)
        return timed_out

    # ---------- 内部方法 ----------

    def _scheduler_for(self, group_id: str, group: StationGroupConfig | None) -> Any:
        """取工站群对应的调度系统客户端，按工站群缓存。

        Args:
            group_id: 工站群标识。
            group: 工站群配置。

        Returns:
            调度系统客户端。
        """
        with self._lock:
            scheduler = self._schedulers.get(group_id)
            if scheduler is None or getattr(scheduler, "group", None) is not group:
                scheduler = self._scheduler_factory(group_id, group)
                self._schedulers[group_id] = scheduler
            return scheduler

    def _request_delete(self, scheduler: Any, transport: dict) -> None:
        """向调度系统请求删除未结束的子任务，失败只记事件，等下一次扫描重试。

        Args:
            scheduler: 调度系统客户端。
            transport: 转运记录的快照。
        """
        try:
            scheduler.cancel_transport(transport)
        except AgvSchedulerError as exc:
            logger.warning("转运 %s 请求删除任务失败：%s", transport["transport_id"], exc.message)
            with self._lock:
                stored = self._repository.get(transport["transport_id"])
                if stored is not None:
                    self._append_event(stored, "cancel_failed", f"请求删除任务失败：{exc.message}")
                    self._save(stored)

    def _mark_arrived(self, transport: dict, serial: str) -> None:
        """记录子任务到达作业点。

        Args:
            transport: 转运记录。
            serial: 子任务编号。
        """
        leg_name = self._leg_name(transport, serial)
        leg = transport["legs"].get(leg_name or "")
        if leg is None or leg["status"] in (LEG_FINISHED, LEG_CANCELED, LEG_ARRIVED):
            return
        leg["status"] = LEG_ARRIVED
        leg["arrived_at"] = self._clock()
        where = "取料点" if leg_name == "pick" else "放料点"
        self._append_event(transport, "arrived", f"小车到达{where}")
        self._advance(transport)

    def _mark_finished(self, transport: dict, serial: str, finish_type: int) -> None:
        """记录子任务完成，并据此推进转运状态。

        Args:
            transport: 转运记录。
            serial: 子任务编号。
            finish_type: 完成类型，1 正常完成，2 人工强制完成。
        """
        leg_name = self._leg_name(transport, serial)
        leg = transport["legs"].get(leg_name or "")
        if leg is None or leg["status"] in (LEG_FINISHED, LEG_CANCELED):
            return
        leg["status"] = LEG_FINISHED
        leg["finished_at"] = self._clock()
        leg["finish_type"] = finish_type
        what = "取料" if leg_name == "pick" else "放料"
        if finish_type == 2:
            transport["warnings"].append(f"{what}子任务是人工强制完成的")
        self._append_event(
            transport,
            "leg_finished",
            f"{what}完成" + ("（人工强制完成）" if finish_type == 2 else ""),
        )
        self._advance(transport)

    def _advance(self, transport: dict) -> None:
        """按子任务状态重新推导转运状态。

        Args:
            transport: 转运记录。
        """
        status = self._status_from_legs(transport)
        previous = transport["status"]
        transport["status"] = status
        if status == STATUS_PICKED and previous != STATUS_PICKED:
            self._append_event(transport, "picked", "已取料，前往终点")
        if status in TERMINAL_STATUSES and transport.get("finished_at") is None:
            transport["finished_at"] = self._clock()

    @staticmethod
    def _status_from_legs(transport: dict) -> str:
        """按子任务状态推导转运状态；已到终态的保持不变。

        Args:
            transport: 转运记录。

        Returns:
            转运状态。
        """
        status = transport["status"]
        if status in TERMINAL_STATUSES or status == STATUS_CANCELING:
            return status
        legs = transport["legs"]
        pick = legs.get("pick")
        drop = legs.get("drop")
        if pick is not None and drop is not None:
            if drop["status"] == LEG_FINISHED:
                return STATUS_SUCCEEDED
            if pick["status"] == LEG_FINISHED:
                return STATUS_DELIVERING if drop["status"] == LEG_ARRIVED else STATUS_PICKED
            if pick["status"] == LEG_ARRIVED:
                return STATUS_PICKING
            return STATUS_SUBMITTED
        single = pick or drop
        if single["status"] == LEG_FINISHED:
            return STATUS_SUCCEEDED
        if single["status"] == LEG_ARRIVED:
            return STATUS_PICKING if pick is not None else STATUS_DELIVERING
        return STATUS_SUBMITTED

    def _fail(self, transport: dict, code: str, message: str) -> None:
        """把转运标为失败。

        Args:
            transport: 转运记录。
            code: 错误码。
            message: 错误说明。
        """
        transport["status"] = STATUS_FAILED
        transport["error"] = {"code": code, "message": message}
        transport["finished_at"] = self._clock()
        self._append_event(transport, "failed", message)

    def _save(self, transport: dict) -> None:
        """更新修改时间并写回转运记录。

        Args:
            transport: 转运记录。
        """
        transport["updated_at"] = self._clock()
        self._repository.save(transport)

    def _save_robot_status(self, group_id: str, event: dict) -> None:
        """保存一台小车的实时状态。

        Args:
            group_id: 工站群标识。
            event: 状态上报事件。
        """
        agv_serial = as_text(event.get("agv_serial"))
        if not agv_serial:
            return
        self._robots.upsert(
            group_id,
            agv_serial,
            {
                key: event.get(key)
                for key in (
                    "status",
                    "stopped_type",
                    "error_data",
                    "capacity_remain",
                    "voltage",
                    "position",
                    "target",
                    "task_serial",
                )
            },
        )

    @staticmethod
    def _leg_name(transport: dict, serial: str) -> str | None:
        """找出子任务编号属于哪个子任务。

        Args:
            transport: 转运记录。
            serial: 子任务编号。

        Returns:
            pick、drop；不属于这次转运时为 None。
        """
        for name, leg in transport["legs"].items():
            if leg.get("task_serial") == serial:
                return name
        return None

    @staticmethod
    def _leg_option_code(transport: dict, leg_name: str | None) -> str:
        """取下发给调度系统的该子任务操作码。

        Args:
            transport: 转运记录。
            leg_name: 子任务名。

        Returns:
            操作码；没有下发记录时为空串。
        """
        serial = (transport["legs"].get(leg_name or "") or {}).get("task_serial")
        for item in (transport.get("request") or {}).get("sub_task") or []:
            if item.get("task_serial") == serial:
                return str(item.get("option_code") or "")
        return ""

    def _append_event(self, transport: dict, event_type: str, message: str) -> None:
        """往转运记录的事件流水里追加一条。

        Args:
            transport: 转运记录。
            event_type: 事件类型。
            message: 事件说明。
        """
        transport["events"].append(
            {"at": self._clock(), "type": event_type, "message": message}
        )

    @staticmethod
    def _station_name(group: StationGroupConfig, station_key: str) -> str:
        """取工站在调度系统里登记的名称。

        Args:
            group: 工站群配置。
            station_key: 设备标识。

        Returns:
            工站名称。
        """
        return group.stations[station_key].name


def _cancel_message(reason: str) -> str:
    """把取消原因翻译成给用户看的说明。

    Args:
        reason: 取消原因。

    Returns:
        说明文本。
    """
    return {
        "timeout": "转运超时，已请求取消",
        "platform": "平台请求取消",
    }.get(reason, "调度系统侧删除了任务")


def _as_utc(value: Any) -> datetime | None:
    """把时间统一成带时区的 UTC 时间。

    Mongo 读回的时间不带时区，但入库时统一是 UTC。

    Args:
        value: 时间对象或空值。

    Returns:
        带 UTC 时区的时间；空值返回 None。
    """
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _lookup_device(device_key: str):
    """取平台里的设备资源。

    Args:
        device_key: 设备标识。

    Returns:
        设备资源；不存在时为 None。
    """
    from app.devices.registry import get_device  # 延迟导入，避免装配时循环引用

    return get_device(device_key)


def to_wire(value: Any) -> Any:
    """把返回给前端的数据里的时间统一成带 UTC 时区的 ISO 文本。

    Mongo 读回的时间不带时区，直接序列化后浏览器会当成本地时间，差出一个时区。

    Args:
        value: 任意数据，递归处理字典与列表。

    Returns:
        时间字段已带时区的新数据。
    """
    if isinstance(value, datetime):
        return _as_utc(value).isoformat()
    if isinstance(value, dict):
        return {key: to_wire(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_wire(item) for item in value]
    return value

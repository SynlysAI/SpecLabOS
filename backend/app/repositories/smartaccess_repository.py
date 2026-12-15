"""SmartAccess 模板和运行记录仓储。"""

from datetime import datetime, timezone
from uuid import uuid4

from app.schemas.smartaccess import (
    SmartAccessRunCreateRequest,
    SmartAccessRunEventRequest,
    SmartAccessTemplatePublishRequest,
)


def _now_text() -> str:
    """返回当前 UTC ISO 时间文本。

    Returns:
        当前时间文本。
    """
    return datetime.now(timezone.utc).isoformat()


class SmartAccessRunNotFoundError(Exception):
    """SmartAccess 运行不存在错误。"""


class SmartAccessTemplateVersionExists(Exception):
    """SmartAccess 模板版本已存在。"""


class SmartAccessRepository:
    """SmartAccess 模板、运行和事件 MongoDB 仓储。"""

    def __init__(self, database) -> None:
        """初始化仓储。

        Args:
            database: MongoDB 数据库实例。
        """
        self._templates = database["smartaccess_templates"]
        self._runs = database["smartaccess_runs"]
        self._events = database["smartaccess_run_events"]

    def publish_template(
        self,
        payload: SmartAccessTemplatePublishRequest,
    ) -> dict:
        """保存或更新 SmartAccess 模板快照。

        Args:
            payload: 模板发布请求。

        Returns:
            模板记录。
        """
        now = _now_text()
        workflow = payload.workflow
        metadata = workflow.get("metadata", {}) if isinstance(workflow, dict) else {}
        steps = workflow.get("steps", []) if isinstance(workflow, dict) else []
        record = {
            "template_id": payload.template_id,
            "template_version": payload.template_version,
            "workflow_id": payload.workflow_id or metadata.get("workflow_id", ""),
            "name": payload.name or payload.workflow_id or payload.template_id,
            "description": payload.description,
            "anchor_profile": payload.anchor_profile
            or metadata.get("anchor_profile", ""),
            "source_device_id": payload.source_device_id,
            "source": "smartaccess",
            "status": "published",
            "step_count": len(steps) if isinstance(steps, list) else 0,
            "workflow": workflow,
            "published_by": payload.published_by,
            "updated_at": now,
        }
        existing = self._templates.find_one(
            {
                "template_id": payload.template_id,
                "template_version": payload.template_version,
                "source_device_id": payload.source_device_id,
            }
        )
        if existing:
            if existing.get("source") == "web":
                raise SmartAccessTemplateVersionExists(
                    f"{payload.template_id}@{payload.template_version} 已由平台创建，"
                    "不能用站端发布覆盖"
                )
            record["published_at"] = existing.get("published_at", now)
        else:
            record["published_at"] = now
        self._templates.update_one(
            {
                "template_id": payload.template_id,
                "template_version": payload.template_version,
                "source_device_id": payload.source_device_id,
            },
            {"$set": record},
            upsert=True,
        )
        return dict(record)

    def insert_template(self, record: dict) -> dict:
        """插入一条不可覆盖的模板记录（云端创建的模板）。

        Args:
            record: 模板记录。

        Returns:
            入库后的模板记录。

        Raises:
            SmartAccessTemplateVersionExists: 同一模板 ID、版本与执行端的记录已存在。
        """
        query = {
            "template_id": record["template_id"],
            "template_version": record["template_version"],
            "source_device_id": record["source_device_id"],
        }
        if self._templates.find_one(query) is not None:
            raise SmartAccessTemplateVersionExists(
                f"{record['template_id']}@{record['template_version']} 已存在"
            )
        self._templates.insert_one(dict(record))
        return dict(record)

    def update_web_template(self, record: dict) -> dict | None:
        """原地覆盖云端创建的模板记录，保留首次发布人与发布时间。

        Args:
            record: 模板记录，按模板 ID、版本与执行端定位已存在的记录。

        Returns:
            覆盖后的模板记录；记录不存在时为 None。

        Raises:
            SmartAccessTemplateVersionExists: 同键记录由站端发布，不能用云端保存覆盖。
        """
        query = {
            "template_id": record["template_id"],
            "template_version": record["template_version"],
            "source_device_id": record["source_device_id"],
        }
        existing = self._templates.find_one(query)
        if existing is None:
            return None
        if existing.get("source") != "web":
            raise SmartAccessTemplateVersionExists(
                f"{record['template_id']}@{record['template_version']} 由站端发布，"
                "不能用云端保存覆盖"
            )
        document = dict(record)
        for field in ("published_at", "published_by", "created_by"):
            if existing.get(field):
                document[field] = existing[field]
        self._templates.update_one(query, {"$set": document})
        return dict(document)

    def list_templates(
        self,
        keyword: str | None = None,
        device_id: str | None = None,
        source_device_id: str | None = None,
        status: str | None = None,
        source: str | None = None,
    ) -> list[dict]:
        """查询 SmartAccess 模板列表。

        Args:
            keyword: 搜索关键字。
            device_id: 兼容旧参数，按锚点配置过滤。
            source_device_id: 发布模板的 SmartAccess 执行端 ID。
            status: 模板状态。
            source: 模板来源，smartaccess 为站端发布，web 为云端创建。

        Returns:
            模板记录列表。
        """
        query: dict = {}
        if status:
            query["status"] = status
        if source:
            query["source"] = source
        if device_id:
            query["anchor_profile"] = device_id
        if source_device_id:
            query["source_device_id"] = source_device_id
        records = list(self._templates.find(query).sort("updated_at", -1))
        if keyword:
            needle = keyword.lower()
            records = [
                item for item in records
                if needle in " ".join(
                    [
                        str(item.get("template_id", "")),
                        str(item.get("template_version", "")),
                        str(item.get("workflow_id", "")),
                        str(item.get("name", "")),
                        str(item.get("anchor_profile", "")),
                    ]
                ).lower()
            ]
        return records

    def get_template(
        self,
        template_id: str,
        template_version: str,
        source_device_id: str | None = None,
    ) -> dict | None:
        """读取指定模板版本。

        Args:
            template_id: 模板 ID。
            template_version: 模板版本。
            source_device_id: 发布模板的执行端 ID；提供时优先精确匹配该执行端的
                记录，未命中时回退到同 ID+版本中最近更新的记录，兼容历史数据
                中 source_device_id 为空的模板。

        Returns:
            模板记录，不存在时返回 None。
        """
        query = {"template_id": template_id, "template_version": template_version}
        if source_device_id:
            exact = self._templates.find_one(
                {**query, "source_device_id": source_device_id}
            )
            if exact is not None:
                return exact
        return self._templates.find_one(query, sort=[("updated_at", -1)])

    def delete_template(
        self,
        template_id: str,
        template_version: str,
        source_device_id: str | None = None,
    ) -> bool:
        """删除指定模板版本。

        Args:
            template_id: 模板 ID。
            template_version: 模板版本。
            source_device_id: 发布模板的执行端 ID；提供时仅删除该执行端的
                记录且不回退，避免误删其他执行端的同名模板。

        Returns:
            是否成功删除。
        """
        query = {"template_id": template_id, "template_version": template_version}
        if source_device_id:
            query["source_device_id"] = source_device_id
        result = self._templates.delete_one(query)
        return result.deleted_count > 0

    def delete_templates_by_device(self, device_id: str) -> int:
        """下线挂在指定仪器上的已发布模板。

        Args:
            device_id: 仪器设备 ID 或执行端 ID。

        Returns:
            删除的模板数量。
        """
        if not device_id:
            return 0
        result = self._templates.delete_many(
            {
                "$or": [
                    {"anchor_profile": device_id},
                    {"source_device_id": device_id},
                ]
            }
        )
        return int(result.deleted_count)

    def create_run(
        self,
        template: dict,
        payload: SmartAccessRunCreateRequest,
    ) -> dict:
        """创建 SmartAccess 远程运行记录。

        Args:
            template: 模板记录。
            payload: 运行创建请求。

        Returns:
            运行记录。
        """
        workflow = dict(template.get("workflow") or {})
        record = {
            "run_id": f"sa_run_{uuid4().hex[:12]}",
            "template_id": payload.template_id,
            "template_version": payload.template_version,
            "workflow_id": template.get("workflow_id", ""),
            "workflow_name": template.get("name", ""),
            "smartaccess_node_id": payload.smartaccess_node_id,
            "target_device_id": payload.target_device_id,
            "anchor_profile": template.get("anchor_profile", ""),
            "status": "queued",
            "current_step_index": 0,
            "total_steps": int(template.get("step_count") or 0),
            "requested_by": payload.requested_by,
            "template_source": template.get("source") or "smartaccess",
            "requested_at": _now_text(),
            "started_at": None,
            "finished_at": None,
            "workflow_snapshot": workflow,
            "summary": {},
            "last_error": "",
        }
        self._runs.insert_one(record)
        return dict(record)

    def list_runs(self) -> list[dict]:
        """查询 SmartAccess 运行列表。

        Returns:
            运行记录列表。
        """
        return list(self._runs.find({}).sort("requested_at", -1))

    def get_run(self, run_id: str) -> dict | None:
        """读取 SmartAccess 运行详情。

        Args:
            run_id: 平台运行 ID。

        Returns:
            运行记录，不存在时返回 None。
        """
        record = self._runs.find_one({"run_id": run_id})
        if record is None:
            return None
        record["events"] = list(
            self._events.find({"run_id": run_id}).sort("created_at", 1)
        )
        return record

    def append_event(
        self,
        run_id: str,
        payload: SmartAccessRunEventRequest,
    ) -> dict:
        """追加运行事件并推进运行状态。

        Args:
            run_id: 平台运行 ID。
            payload: 事件请求。

        Returns:
            事件记录。
        """
        if self._runs.find_one({"run_id": run_id}) is None:
            raise SmartAccessRunNotFoundError("SmartAccess 运行不存在")

        existing = self._events.find_one(
            {"run_id": run_id, "event_id": payload.event_id}
        )
        if existing:
            return existing
        event = {
            "event_id": payload.event_id,
            "run_id": run_id,
            "event_type": payload.event_type,
            "step_id": payload.step_id,
            "step_index": payload.step_index,
            "status": payload.status,
            "payload": payload.payload,
            "created_at": _now_text(),
        }
        self._events.insert_one(event)
        self._apply_event_to_run(run_id, event)
        return dict(event)

    def find_stale_runs(
        self,
        queued_cutoff_iso: str,
        step_cutoff_iso: str,
    ) -> dict[str, list[dict]]:
        """查找超时的 queued 与 running 任务。

        Args:
            queued_cutoff_iso: 排队超时阈值（ISO 文本），requested_at 早于此值即超时。
            step_cutoff_iso: 单步超时阈值（ISO 文本），最近事件早于此值即卡死。

        Returns:
            {"queued": [...], "running": [...]} 两类超时运行记录。
        """
        queued_stale = list(
            self._runs.find(
                {
                    "status": "queued",
                    "requested_at": {"$lt": queued_cutoff_iso},
                }
            )
        )
        running_stale = list(
            self._runs.aggregate(
                [
                    {"$match": {"status": "running"}},
                    {
                        "$lookup": {
                            "from": "smartaccess_run_events",
                            "localField": "run_id",
                            "foreignField": "run_id",
                            "as": "events",
                        }
                    },
                    {
                        "$addFields": {
                            "last_event_at": {
                                "$ifNull": [
                                    {"$max": "$events.created_at"},
                                    "",
                                ]
                            }
                        }
                    },
                    {"$match": {"last_event_at": {"$lt": step_cutoff_iso}}},
                ]
            )
        )
        return {"queued": queued_stale, "running": running_stale}

    def _apply_event_to_run(self, run_id: str, event: dict) -> None:
        """根据事件更新运行记录。

        Args:
            run_id: 平台运行 ID。
            event: 已落库事件。
        """
        status = event.get("status") or ""
        event_type = event.get("event_type") or ""
        updates: dict = {}
        if status:
            updates["status"] = status
        if event_type == "step.completed" and event.get("step_index") is not None:
            # 步骤完成时把进度推进到"已完成步骤数 = step_index + 1"
            updates["current_step_index"] = int(event["step_index"]) + 1
        elif event_type == "run.completed":
            # 运行完成时兜底把进度推到总数，避免最后一步完成后 run 级事件丢失导致少 1
            run = self._runs.find_one({"run_id": run_id})
            if run:
                updates["current_step_index"] = int(run.get("total_steps") or 0)
        if event_type == "run.started":
            updates["started_at"] = event["created_at"]
            updates["status"] = status or "running"
        if event_type in {"run.completed", "run.failed", "run.cancelled", "run.rejected"}:
            updates["finished_at"] = event["created_at"]
        if status in {"failed", "rejected"}:
            updates["last_error"] = str(event.get("payload", {}).get("error", ""))
        if updates:
            self._runs.update_one({"run_id": run_id}, {"$set": updates})

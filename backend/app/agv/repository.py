"""AGV 转运任务与小车状态的仓储。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pymongo import DESCENDING


class AgvTransportRepository:
    """AGV 转运记录，记录按转运编号唯一，另按子任务编号建索引供回调关联。"""

    COLLECTION = "agv_transports"

    def __init__(self, database) -> None:
        """初始化仓储。

        Args:
            database: MongoDB 数据库实例。
        """
        self._transports = database[self.COLLECTION]
        self._transports.create_index("transport_id", unique=True)
        self._transports.create_index("task_serials")

    def insert(self, record: dict) -> dict:
        """写入一条转运记录。

        Args:
            record: 转运记录。

        Returns:
            入库后的转运记录。
        """
        self._transports.insert_one(dict(record))
        return dict(record)

    def get(self, transport_id: str) -> dict | None:
        """按转运编号读取记录。

        Args:
            transport_id: 转运编号。

        Returns:
            转运记录；不存在时为 None。
        """
        return self._strip(self._transports.find_one({"transport_id": transport_id}))

    def find_by_task_serial(self, task_serial: str) -> dict | None:
        """按子任务编号找到所属的转运，回调里只带子任务编号。

        Args:
            task_serial: 下发给调度系统的子任务编号。

        Returns:
            转运记录；不存在时为 None。
        """
        if not task_serial:
            return None
        return self._strip(self._transports.find_one({"task_serials": task_serial}))

    def save(self, record: dict) -> dict:
        """整体写回转运记录，不存在时插入。

        Args:
            record: 转运记录。

        Returns:
            写回后的转运记录。
        """
        document = dict(record)
        document.pop("_id", None)
        self._transports.update_one(
            {"transport_id": record["transport_id"]},
            {"$set": document},
            upsert=True,
        )
        return document

    def list(
        self,
        group_id: str | None = None,
        status: str | None = None,
        limit: int = 50,
    ) -> list[dict]:
        """按创建时间倒序列出转运记录。

        Args:
            group_id: 按工站群过滤。
            status: 按状态过滤。
            limit: 最多返回的条数。

        Returns:
            转运记录列表。
        """
        query: dict[str, Any] = {}
        if group_id:
            query["group_id"] = group_id
        if status:
            query["status"] = status
        return [
            self._strip(item)
            for item in self._transports.find(query)
            .sort("created_at", DESCENDING)
            .limit(max(int(limit), 1))
        ]

    def list_active(self) -> list[dict]:
        """列出还没到终态的转运记录，供超时扫描使用。

        Returns:
            未结束的转运记录列表。
        """
        return [
            self._strip(item)
            for item in self._transports.find({"finished_at": None}).sort("created_at", 1)
        ]

    @staticmethod
    def _strip(document: dict | None) -> dict | None:
        """去掉 Mongo 的内部主键。

        Args:
            document: Mongo 文档。

        Returns:
            不带 _id 的字典；入参为 None 时返回 None。
        """
        if document is None:
            return None
        item = dict(document)
        item.pop("_id", None)
        return item


class AgvRobotStatusRepository:
    """AGV 小车的实时状态，来自调度系统的状态上报。"""

    COLLECTION = "agv_robot_status"

    def __init__(self, database) -> None:
        """初始化仓储。

        Args:
            database: MongoDB 数据库实例。
        """
        self._robots = database[self.COLLECTION]
        self._robots.create_index([("group_id", 1), ("agv_serial", 1)], unique=True)

    def upsert(self, group_id: str, agv_serial: str, status: dict) -> dict:
        """写入或更新一台小车的状态。

        Args:
            group_id: 工站群标识。
            agv_serial: 小车编号。
            status: 状态内容。

        Returns:
            写入后的状态记录。
        """
        document = {
            "group_id": group_id,
            "agv_serial": agv_serial,
            **status,
            "updated_at": datetime.now(timezone.utc),
        }
        self._robots.update_one(
            {"group_id": group_id, "agv_serial": agv_serial},
            {"$set": document},
            upsert=True,
        )
        return document

    def list(self, group_id: str | None = None) -> list[dict]:
        """列出小车状态。

        Args:
            group_id: 按工站群过滤。

        Returns:
            状态记录列表。
        """
        query: dict[str, Any] = {}
        if group_id:
            query["group_id"] = group_id
        return [self._strip(item) for item in self._robots.find(query)]

    @staticmethod
    def _strip(document: dict | None) -> dict | None:
        """去掉 Mongo 的内部主键。

        Args:
            document: Mongo 文档。

        Returns:
            不带 _id 的字典；入参为 None 时返回 None。
        """
        if document is None:
            return None
        item = dict(document)
        item.pop("_id", None)
        return item

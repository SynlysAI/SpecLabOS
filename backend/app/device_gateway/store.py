"""任务账本：SQLite 里的一张 tasks 表。"""

import json
import sqlite3
import threading
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY,
    device_id TEXT NOT NULL,
    client_task_id TEXT,
    task_type TEXT NOT NULL,
    status TEXT NOT NULL,
    progress INTEGER NOT NULL DEFAULT 0,
    step TEXT NOT NULL DEFAULT '',
    params TEXT NOT NULL,
    error TEXT,
    result TEXT,
    result_ready INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    started_at TEXT,
    ended_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_tasks_device_client
    ON tasks (device_id, client_task_id) WHERE client_task_id IS NOT NULL;
"""

_INSERT_SQL = (
    "INSERT INTO tasks (task_id, device_id, client_task_id, task_type, status, progress,"
    " step, params, error, result, result_ready, created_at, started_at, ended_at)"
    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
)
_TERMINAL_STATUSES = ("COMPLETED", "FAILED", "CANCELED")
# 可以用 update 写入的三类列
_JSON_COLUMNS = ("params", "error", "result")
_TEXT_COLUMNS = (
    "status",
    "step",
    "client_task_id",
    "created_at",
    "started_at",
    "ended_at",
)
_INT_COLUMNS = ("progress", "result_ready")


class TaskStore:
    """任务账本。同一个连接被多个线程共用，操作串行化。"""

    def __init__(self, path: str) -> None:
        """打开账本，表不存在时建表。

        Args:
            path: SQLite 文件路径；":memory:" 表示只用内存。
        """
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(_SCHEMA)
            self._conn.commit()

    @staticmethod
    def _dump(value: Any) -> str:
        """把对象存成 JSON 文本。

        Args:
            value: 对象。

        Returns:
            JSON 文本。
        """
        return json.dumps(value, ensure_ascii=False, default=str)

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> dict[str, Any]:
        """把一行整理成任务记录，JSON 列还原成对象。

        Args:
            row: 查询结果的一行。

        Returns:
            任务记录。
        """
        record = dict(row)
        record["params"] = json.loads(record["params"] or "{}")
        record["error"] = json.loads(record["error"]) if record["error"] else None
        record["result"] = json.loads(record["result"]) if record["result"] else None
        record["result_ready"] = bool(record["result_ready"])
        return record

    def insert(self, record: dict[str, Any]) -> None:
        """写入一条任务记录。

        Args:
            record: 任务记录，至少含 task_id、device_id、task_type、status、params、created_at。
        """
        with self._lock:
            self._conn.execute(
                _INSERT_SQL,
                (
                    record["task_id"],
                    record["device_id"],
                    record.get("client_task_id"),
                    record["task_type"],
                    record["status"],
                    int(record.get("progress") or 0),
                    record.get("step") or "",
                    self._dump(record.get("params") or {}),
                    self._dump(record["error"]) if record.get("error") else None,
                    self._dump(record["result"]) if record.get("result") is not None else None,
                    1 if record.get("result_ready") else 0,
                    record["created_at"],
                    record.get("started_at"),
                    record.get("ended_at"),
                ),
            )
            self._conn.commit()

    def update(self, task_id: str, **fields: Any) -> None:
        """更新一条任务记录的部分列。

        Args:
            task_id: 任务 ID。

        Raises:
            ValueError: 出现了不允许更新的列。
        """
        if not fields:
            return
        assignments = []
        values: list[Any] = []
        for column, value in fields.items():
            if column in _JSON_COLUMNS:
                assignments.append(f"{column} = ?")
                values.append(self._dump(value) if value is not None else None)
            elif column in _TEXT_COLUMNS:
                assignments.append(f"{column} = ?")
                values.append(None if value is None else str(value))
            elif column in _INT_COLUMNS:
                assignments.append(f"{column} = ?")
                values.append(int(bool(value)) if column == "result_ready" else int(value))
            else:
                raise ValueError(f"任务账本不支持更新列 {column}")
        values.append(task_id)
        with self._lock:
            self._conn.execute(
                f"UPDATE tasks SET {', '.join(assignments)} WHERE task_id = ?",
                values,
            )
            self._conn.commit()

    def get(self, task_id: str) -> dict[str, Any] | None:
        """按任务 ID 取记录。

        Args:
            task_id: 任务 ID。

        Returns:
            任务记录；不存在时为 None。
        """
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
        return self._row_to_record(row) if row is not None else None

    def find_by_client_task_id(
        self, device_id: str, client_task_id: str
    ) -> dict[str, Any] | None:
        """按幂等键取记录。

        Args:
            device_id: 设备标识。
            client_task_id: 幂等键。

        Returns:
            任务记录；不存在时为 None。
        """
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM tasks WHERE device_id = ? AND client_task_id = ?",
                (device_id, client_task_id),
            ).fetchone()
        return self._row_to_record(row) if row is not None else None

    def list_tasks(
        self,
        device_id: str,
        *,
        status: str | None = None,
        task_type: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        """分页列出某台设备的任务，最新的在前。

        Args:
            device_id: 设备标识。
            status: 按状态过滤。
            task_type: 按任务类型过滤。
            page: 页码，从 1 开始。
            page_size: 每页条数。

        Returns:
            （任务记录列表，总数）。
        """
        clauses = ["device_id = ?"]
        params: list[Any] = [device_id]
        if status:
            clauses.append("status = ?")
            params.append(status)
        if task_type:
            clauses.append("task_type = ?")
            params.append(task_type)
        where = " AND ".join(clauses)
        with self._lock:
            total = self._conn.execute(
                f"SELECT COUNT(*) FROM tasks WHERE {where}", params
            ).fetchone()[0]
            offset = (max(page, 1) - 1) * page_size
            rows = self._conn.execute(
                f"SELECT * FROM tasks WHERE {where} ORDER BY created_at DESC, rowid DESC"
                " LIMIT ? OFFSET ?",
                [*params, page_size, offset],
            ).fetchall()
        return [self._row_to_record(row) for row in rows], int(total)

    def unfinished_tasks(self) -> list[dict[str, Any]]:
        """列出所有还没结束的任务。

        Returns:
            任务记录列表。
        """
        placeholders = ", ".join("?" for _ in _TERMINAL_STATUSES)
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM tasks WHERE status NOT IN ({placeholders})",
                _TERMINAL_STATUSES,
            ).fetchall()
        return [self._row_to_record(row) for row in rows]

    def delete_finished_before(self, cutoff: str) -> int:
        """删除结束时间早于截止时间的已结束任务。

        Args:
            cutoff: 截止时间，ISO 8601 文本。

        Returns:
            删除的条数。
        """
        placeholders = ", ".join("?" for _ in _TERMINAL_STATUSES)
        with self._lock:
            cursor = self._conn.execute(
                f"DELETE FROM tasks WHERE status IN ({placeholders})"
                " AND ended_at IS NOT NULL AND ended_at < ?",
                [*_TERMINAL_STATUSES, cutoff],
            )
            self._conn.commit()
        return cursor.rowcount

    def close(self) -> None:
        """关闭账本。"""
        with self._lock:
            self._conn.close()

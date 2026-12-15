"""工作流仓储实现。"""

from datetime import datetime, timezone
from uuid import uuid4

from app.domain.enums import StepRunStatus, WorkflowRunStatus
from app.domain.models import (
    WorkflowDefinitionCreate,
    WorkflowDefinitionRecord,
    WorkflowRunRecord,
)

# 服务重启时中断运行写的原因，运行级摘要与被中断的步骤结果里都是这一句
INTERRUPTED_ERROR = "服务重启，运行被中断"
# 步骤级起止时间精确到秒：运行详情的进度管线按它计算已运行时长，分钟精度会差出近一分钟
STEP_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


class WorkflowRepository:
    """工作流定义与运行记录仓储。"""

    def __init__(self, database) -> None:
        """初始化工作流仓储。

        Args:
            database: MongoDB 数据库实例。
        """
        self._definitions = database["workflow_definitions"]
        self._runs = database["workflow_runs"]

    def create_definition(
        self,
        definition: WorkflowDefinitionCreate,
    ) -> WorkflowDefinitionRecord:
        """创建工作流定义。

        Args:
            definition: 待创建的工作流定义。

        Returns:
            持久化后的工作流定义记录。
        """
        record = WorkflowDefinitionRecord(
            workflow_id=str(uuid4()),
            created_at=datetime.now(timezone.utc),
            **definition.model_dump(),
        )
        self._definitions.insert_one(record.model_dump(mode="python"))
        return record

    def create_run(
        self,
        definition: WorkflowDefinitionRecord,
        template_id: str = "",
        template_version: str = "",
    ) -> WorkflowRunRecord:
        """根据工作流定义创建运行记录。

        Args:
            definition: 已持久化的工作流定义。
            template_id: 所属模板 ID。
            template_version: 所属模板版本。

        Returns:
            新建的工作流运行记录。
        """
        run = WorkflowRunRecord.from_definition(
            definition,
            template_id=template_id,
            template_version=template_version,
        )
        self._runs.insert_one(run.model_dump(mode="python"))
        return run

    def list_definitions(self) -> list[dict]:
        """列出所有工作流定义记录。

        Returns:
            按创建时间倒序排列的工作流定义列表。
        """
        return list(self._definitions.find().sort("created_at", -1))

    def get_run(self, run_id: str) -> dict | None:
        """根据运行标识获取工作流运行记录。

        Args:
            run_id: 工作流运行标识。

        Returns:
            对应运行记录，若不存在则返回 None。
        """
        return self._runs.find_one({"run_id": run_id})

    def list_runs_by_status(self, statuses: list[str]) -> list[dict]:
        """按状态列出工作流运行记录。

        Args:
            statuses: 目标状态列表。

        Returns:
            匹配状态的运行记录列表。
        """
        return list(
            self._runs.find({"status": {"$in": statuses}}).sort("created_at", 1)
        )

    def mark_run_queued(self, run_id: str) -> None:
        """将工作流运行标记为排队中。

        Args:
            run_id: 工作流运行标识。
        """
        self._runs.update_one(
            {"run_id": run_id},
            {
                "$set": {
                    "status": WorkflowRunStatus.QUEUED.value,
                    "current_step_index": 0,
                }
            },
        )

    def mark_run_started(self, run_id: str) -> None:
        """将工作流运行标记为执行中。

        Args:
            run_id: 工作流运行标识。
        """
        self._runs.update_one(
            {"run_id": run_id},
            {
                "$set": {
                    "status": WorkflowRunStatus.RUNNING.value,
                    "started_at": datetime.now(timezone.utc),
                    "finished_at": None,
                }
            },
        )

    def mark_step_running(
        self,
        run_id: str,
        step_index: int,
        current_step_index: int,
    ) -> None:
        """将指定步骤标记为执行中。

        Args:
            run_id: 工作流运行标识。
            step_index: 步骤索引。
            current_step_index: 当前执行步骤序号。
        """
        now_text = datetime.now().strftime(STEP_TIME_FORMAT)
        self._runs.update_one(
            {"run_id": run_id},
            {
                "$set": {
                    "status": WorkflowRunStatus.RUNNING.value,
                    "current_step_index": current_step_index,
                    f"step_runs.{step_index}.status": StepRunStatus.RUNNING.value,
                    f"step_runs.{step_index}.started_at": now_text,
                    f"step_runs.{step_index}.finished_at": "",
                }
            },
        )

    def mark_step_pending(self, run_id: str, step_index: int) -> None:
        """将指定步骤重置为待执行状态。

        Args:
            run_id: 工作流运行标识。
            step_index: 步骤索引。
        """
        self._runs.update_one(
            {"run_id": run_id},
            {
                "$set": {
                    f"step_runs.{step_index}.status": StepRunStatus.PENDING.value,
                    f"step_runs.{step_index}.started_at": "",
                    f"step_runs.{step_index}.finished_at": "",
                }
            },
        )

    def mark_step_success(
        self,
        run_id: str,
        step_index: int,
        payload: dict,
    ) -> None:
        """将指定步骤标记为成功。

        Args:
            run_id: 工作流运行标识。
            step_index: 步骤索引。
            payload: 步骤执行结果。
        """
        now_text = datetime.now().strftime(STEP_TIME_FORMAT)
        self._runs.update_one(
            {"run_id": run_id},
            {
                "$set": {
                    f"step_runs.{step_index}.status": StepRunStatus.SUCCESS.value,
                    f"step_runs.{step_index}.finished_at": now_text,
                    f"step_runs.{step_index}.result": payload,
                }
            },
        )

    def mark_step_failed(
        self,
        run_id: str,
        step_index: int,
        payload: dict,
    ) -> None:
        """将指定步骤标记为失败。

        Args:
            run_id: 工作流运行标识。
            step_index: 步骤索引。
            payload: 步骤执行结果或错误信息。
        """
        now_text = datetime.now().strftime(STEP_TIME_FORMAT)
        self._runs.update_one(
            {"run_id": run_id},
            {
                "$set": {
                    f"step_runs.{step_index}.status": StepRunStatus.FAILED.value,
                    f"step_runs.{step_index}.finished_at": now_text,
                    f"step_runs.{step_index}.result": payload,
                }
            },
        )

    def mark_run_success(self, run_id: str, summary: dict | None = None) -> None:
        """将工作流运行标记为成功。

        Args:
            run_id: 工作流运行标识。
            summary: 执行摘要信息。
        """
        self._runs.update_one(
            {"run_id": run_id},
            {
                "$set": {
                    "status": WorkflowRunStatus.SUCCESS.value,
                    "finished_at": datetime.now(timezone.utc),
                    "summary": summary or {},
                }
            },
        )

    def mark_run_failed(self, run_id: str, summary: dict | None = None) -> None:
        """将工作流运行标记为失败。

        Args:
            run_id: 工作流运行标识。
            summary: 失败摘要信息。
        """
        self._runs.update_one(
            {"run_id": run_id},
            {
                "$set": {
                    "status": WorkflowRunStatus.FAILED.value,
                    "finished_at": datetime.now(timezone.utc),
                    "summary": summary or {},
                }
            },
        )

    def mark_interrupted_runs_failed(self) -> int:
        """把上次服务遗留的运行中任务标为失败。

        服务是单进程部署，重启后这些任务没有线程在推进，留着只会永远停在运行中。
        排队中的任务不受影响，会由调度器重新执行。原因写进运行级摘要，也写进
        被中断的步骤结果，运行详情里才看得出这次失败是服务重启造成的。

        Returns:
            被标记的运行数量。
        """
        interrupted = list(
            self._runs.find({"status": WorkflowRunStatus.RUNNING.value})
        )
        finished_at = datetime.now(timezone.utc)
        now_text = datetime.now().strftime(STEP_TIME_FORMAT)
        for run in interrupted:
            updates: dict = {
                "status": WorkflowRunStatus.FAILED.value,
                "finished_at": finished_at,
                "summary": {
                    "error": INTERRUPTED_ERROR,
                    "reason": "interrupted_by_restart",
                },
            }
            for index, step in enumerate(run.get("step_runs", [])):
                if step.get("status") == StepRunStatus.RUNNING.value:
                    updates[f"step_runs.{index}.status"] = StepRunStatus.FAILED.value
                    updates[f"step_runs.{index}.finished_at"] = now_text
                    updates[f"step_runs.{index}.result"] = {"error": INTERRUPTED_ERROR}
            self._runs.update_one({"run_id": run["run_id"]}, {"$set": updates})
        return len(interrupted)

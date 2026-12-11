"""工作流服务。"""

from app.domain.enums import WorkflowRunStatus
from app.domain.models import (
    WorkflowDefinitionCreate,
    WorkflowDefinitionRecord,
    WorkflowStepDefinition,
    WorkflowRunRecord,
)
from app.domain.step_params import resolve_runtime_inputs
from app.repositories.workflow_repository import WorkflowRepository


class WorkflowService:
    """封装工作流定义与运行创建逻辑。"""

    def __init__(self, workflow_repository: WorkflowRepository) -> None:
        """初始化工作流服务。

        Args:
            workflow_repository: 工作流仓储。
        """
        self._workflow_repository = workflow_repository

    def submit_definition(
        self,
        payload: WorkflowDefinitionCreate,
        template_id: str = "",
        template_version: str = "",
    ) -> tuple[WorkflowDefinitionRecord, WorkflowRunRecord]:
        """提交工作流定义并创建初始运行记录。

        Args:
            payload: 待提交的工作流定义。
            template_id: 所属模板 ID；即编即跑时为空。
            template_version: 所属模板版本。

        Returns:
            创建后的工作流定义与运行记录。
        """
        definition = self._workflow_repository.create_definition(payload)
        run = self._workflow_repository.create_run(
            definition,
            template_id=template_id,
            template_version=template_version,
        )
        self._workflow_repository.mark_run_queued(run.run_id)
        run.status = WorkflowRunStatus.QUEUED
        return definition, run

    def create_run_from_template(
        self,
        template: dict,
        runtime_inputs: dict[str, str] | None,
        created_by: str = "web",
    ) -> tuple[WorkflowDefinitionRecord, WorkflowRunRecord]:
        """基于工作流模板创建一次运行。

        Args:
            template: 模板记录，workflow 字段里是步骤序列。
            runtime_inputs: 运行时输入，键是 <步骤ID>.params.<参数路径>。
            created_by: 发起人。

        Returns:
            新建的运行记录定义快照与运行记录。

        Raises:
            ValueError: 运行时输入缺失。
        """
        workflow = template.get("workflow") or {}
        steps = resolve_runtime_inputs(workflow.get("steps") or [], runtime_inputs)
        payload = WorkflowDefinitionCreate(
            name=str(template.get("name") or template.get("template_id") or "工作流"),
            description=str(template.get("description") or ""),
            created_by=created_by,
            source="template",
            steps=[WorkflowStepDefinition.model_validate(step) for step in steps],
        )
        return self.submit_definition(
            payload,
            template_id=str(template.get("template_id") or ""),
            template_version=str(template.get("template_version") or ""),
        )

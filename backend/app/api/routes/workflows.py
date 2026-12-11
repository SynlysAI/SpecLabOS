"""工作流接口路由。"""

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.auth import get_current_user_required
from app.core.datetime_utils import format_datetime
from app.domain.enums import WorkflowRunStatus
from app.domain.models import WorkflowDefinitionCreate, WorkflowStepDefinition
from app.runtime import (
    get_device_permission_service,
    get_smartaccess_service,
    get_workflow_canvas_service,
    get_workflow_repository,
    get_workflow_run_service,
)
from app.services.device_permission_service import DevicePermissionService
from app.services.workflow_service import WorkflowService

from app.api.routes.smartaccess import require_smartaccess_auth

from app.schemas.workflow import (
    WorkflowCreateRequest,
    WorkflowCreateResponse,
    WorkflowListResponse,
    WorkflowRunDetailResponse,
    WorkflowRunListResponse,
)
from app.schemas.workflow_canvas import (
    WorkflowRunCreateRequest,
    WorkflowRunCreateResponse,
)


router = APIRouter(prefix="/api/workflows", tags=["workflows"])

workflow_runs_router = APIRouter(prefix="/api/workflow-runs", tags=["workflow-runs"])


def _get_workflow_service() -> WorkflowService:
    """构建工作流服务。"""
    return WorkflowService(get_workflow_repository())


def _get_permission_service() -> DevicePermissionService:
    """获取设备权限服务单例。"""
    return get_device_permission_service()


def _failure_reason(run: dict) -> str:
    """取运行记录里的失败原因。

    Args:
        run: workflow_runs 里的运行记录。

    Returns:
        运行级摘要里的 error 文本；没有记录失败原因时为空字符串。
    """
    summary = run.get("summary")
    if not isinstance(summary, dict):
        return ""
    return str(summary.get("error") or "")


@router.get("", response_model=WorkflowListResponse)
def list_workflows() -> WorkflowListResponse:
    """返回工作流列表数据。"""
    repository = get_workflow_repository()
    items = []
    for item in repository.list_definitions():
        items.append(
            {
                "workflow_id": item["workflow_id"],
                "name": item["name"],
                "status": "draft",
            }
        )
    return WorkflowListResponse(items=items)


@router.post("", response_model=WorkflowCreateResponse)
def create_workflow(
    payload: WorkflowCreateRequest,
    user: dict = Depends(get_current_user_required),
    permission_service: DevicePermissionService = Depends(_get_permission_service),
) -> WorkflowCreateResponse:
    """创建工作流定义并生成初始运行记录。"""
    invalid_steps = [
        step for step in payload.steps if step.device_key != payload.device_key
    ]
    if invalid_steps:
        raise HTTPException(status_code=400, detail="当前仅支持单设备工作流编排")

    # 工作流提交视为设备控制操作,需要校验用户对目标设备的 control 权限。
    if payload.device_key:
        permission_service.assert_control(user, [payload.device_key])

    workflow_service = _get_workflow_service()
    definition_payload = WorkflowDefinitionCreate(
        name=payload.name,
        description=payload.description,
        created_by=payload.created_by,
        source=payload.source,
        steps=[
            WorkflowStepDefinition(
                step_id=step.step_id,
                device_key=step.device_key,
                action_key=step.action_key,
                display_name=step.display_name,
                params=step.params,
                confirm_params=step.confirm_params,
            )
            for step in payload.steps
        ],
    )
    definition, run = workflow_service.submit_definition(definition_payload)
    return WorkflowCreateResponse(
        workflow_id=definition.workflow_id,
        run_id=run.run_id,
    )


@workflow_runs_router.post("", response_model=WorkflowRunCreateResponse)
def create_workflow_run(
    payload: WorkflowRunCreateRequest,
    user: dict = Depends(get_current_user_required),
    permission_service: DevicePermissionService = Depends(_get_permission_service),
) -> WorkflowRunCreateResponse:
    """基于工作流模板创建一次运行。

    Args:
        payload: 模板标识与运行时输入。
        user: 当前登录用户。
        permission_service: 设备权限服务。

    Returns:
        新建运行的编号与状态。
    """
    canvas_service = get_workflow_canvas_service()
    template = canvas_service.get_template(payload.template_id, payload.template_version)
    if template is None:
        raise HTTPException(status_code=404, detail="工作流模板不存在")
    permission_service.assert_control(user, [template.get("device_key")])
    canvas_service.assert_dispatchable(template)
    try:
        _definition, run = _get_workflow_service().create_run_from_template(
            template,
            payload.runtime_inputs,
            created_by=str(user.get("username") or "web"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return WorkflowRunCreateResponse(run_id=run.run_id, status=run.status)


@workflow_runs_router.get("", response_model=WorkflowRunListResponse)
def list_workflow_runs(
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
    source: str | None = Query(default=None),
) -> WorkflowRunListResponse:
    """返回工作流运行列表数据，API 运行与 SmartAccess 运行合在一个列表里。

    Args:
        keyword: 模糊匹配任务编号与工作流名称。
        status: 按状态过滤。
        source: 按接入方式过滤，speclabos 或 smartaccess。

    Returns:
        按启动时间倒序的运行列表。
    """
    speclabos_items = []
    if source in (None, "", "speclabos"):
        repository = get_workflow_repository()
        for item in repository.list_runs_by_status(
            [
                WorkflowRunStatus.PENDING.value,
                WorkflowRunStatus.QUEUED.value,
                WorkflowRunStatus.RUNNING.value,
                WorkflowRunStatus.SUCCESS.value,
                WorkflowRunStatus.FAILED.value,
                WorkflowRunStatus.CANCELLED.value,
            ]
        )[::-1]:
            speclabos_items.append(
                {
                    "run_id": item["run_id"],
                    "workflow_name": item["workflow_name"],
                    "device_key": (
                        item.get("step_runs", [{}])[0].get("device_key", "")
                        if item.get("step_runs")
                        else ""
                    ),
                    "status": item["status"],
                    "current_step_index": item.get("current_step_index", 0),
                    "total_steps": item.get("total_steps", 0),
                    "started_at": format_datetime(
                        item.get("started_at") or item.get("created_at")
                    ),
                    "template_id": item.get("template_id") or "",
                    "template_version": item.get("template_version") or "",
                    "source": "speclabos",
                }
            )
    smartaccess_items = (
        get_smartaccess_service().list_runs()
        if source in (None, "", "smartaccess")
        else []
    )
    filtered_items = speclabos_items + smartaccess_items
    if keyword:
        filtered_items = [
            {
                **item,
            }
            for item in filtered_items
            if keyword.lower() in item["run_id"].lower()
            or keyword.lower() in item["workflow_name"].lower()
        ]
    if status:
        filtered_items = [item for item in filtered_items if item["status"] == status]
    # 两种来源各自有序，合并后再按启动时间统一倒序，最新的任务排在最前
    filtered_items.sort(key=lambda item: str(item.get("started_at") or ""), reverse=True)
    return WorkflowRunListResponse(items=filtered_items)


@workflow_runs_router.get("/{run_id}", response_model=WorkflowRunDetailResponse)
def get_workflow_run_detail(run_id: str) -> WorkflowRunDetailResponse:
    """返回单次工作流运行详情，两种来源共用。

    Args:
        run_id: 运行编号；sa_run_ 开头的是 SmartAccess 运行。

    Returns:
        运行详情；API 运行附带事件摘要与数据结果，失败时带失败原因。
    """
    if run_id.startswith("sa_run_"):
        return WorkflowRunDetailResponse.model_validate(
            get_smartaccess_service().get_run(run_id)
        )

    item = get_workflow_repository().get_run(run_id)
    if item is None:
        return WorkflowRunDetailResponse(
            run_id=run_id,
            workflow_name="未找到工作流",
            status=WorkflowRunStatus.CANCELLED.value,
            current_step_index=0,
            total_steps=0,
            trigger_source="manual",
            operator_name="system",
            source="speclabos",
            steps=[],
        )

    attachments = get_workflow_run_service().attachments(item)
    return WorkflowRunDetailResponse(
        run_id=item["run_id"],
        workflow_name=item["workflow_name"],
        status=item["status"],
        current_step_index=item.get("current_step_index", 0),
        total_steps=item.get("total_steps", 0),
        started_at=format_datetime(item.get("started_at") or item.get("created_at")),
        finished_at=format_datetime(item.get("finished_at"))
        if item.get("finished_at")
        else "",
        trigger_source=item.get("trigger_source", "manual"),
        operator_name=item.get("created_by", "system"),
        source="speclabos",
        device_key=(
            (item.get("step_runs") or [{}])[0].get("device_key", "")
            if item.get("step_runs")
            else ""
        ),
        template_id=item.get("template_id") or "",
        template_version=item.get("template_version") or "",
        error=_failure_reason(item),
        steps=[
            {
                "name": step["display_name"],
                "status": step["status"],
                "started_at": format_datetime(step.get("started_at")) if step.get("started_at") else "",
                "finished_at": format_datetime(step.get("finished_at")) if step.get("finished_at") else "",
                "description": step.get("params", {}).get("description", ""),
                "params": step.get("params", {}),
                "result": step.get("result"),
            }
            for step in item.get("step_runs", [])
        ],
        events=attachments["events"],
        data_files=attachments["data_files"],
        data_suggestions=attachments["data_suggestions"],
    )


@workflow_runs_router.post("/{run_id}/data-bindings")
def bind_run_data_file(
    run_id: str,
    payload: dict,
    auth_context: dict = Depends(require_smartaccess_auth),
) -> dict:
    """把数据文件绑定到运行，API 运行与 SmartAccess 运行通用。

    Args:
        run_id: 运行编号。
        payload: 请求体，含 file_id。
        auth_context: SmartAccess 鉴权依赖注入的上下文。

    Returns:
        绑定后的文件投影。
    """
    file_id = str((payload or {}).get("file_id") or "").strip()
    if not file_id:
        raise HTTPException(status_code=400, detail="缺少 file_id")
    return get_workflow_run_service().bind_data_file(run_id, file_id)


@workflow_runs_router.delete("/{run_id}/data-bindings/{file_id}")
def unbind_run_data_file(
    run_id: str,
    file_id: str,
    auth_context: dict = Depends(require_smartaccess_auth),
) -> dict:
    """解除数据文件与运行的绑定。

    Args:
        run_id: 运行编号。
        file_id: 数据文件 ID。
        auth_context: SmartAccess 鉴权依赖注入的上下文。

    Returns:
        解绑后的文件投影。
    """
    return get_workflow_run_service().unbind_data_file(run_id, file_id)

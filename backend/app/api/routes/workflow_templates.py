"""统一的工作流模板接口：API 模板与 SmartAccess 模板放在一起。"""

from fastapi import APIRouter, Depends, HTTPException

from app.api.routes.workflows import _get_permission_service
from app.core.auth import get_current_user_required
from app.core.datetime_utils import format_datetime
from app.runtime import get_smartaccess_service, get_workflow_canvas_service
from app.schemas.workflow_canvas import (
    WorkflowTemplateDetailResponse,
    WorkflowTemplateListResponse,
)
from app.services.device_permission_service import DevicePermissionService

router = APIRouter(prefix="/api/workflow-templates", tags=["workflow-templates"])


@router.get("", response_model=WorkflowTemplateListResponse)
def list_workflow_templates(
    keyword: str | None = None,
    access_type: str | None = None,
    source: str | None = None,
    user: dict = Depends(get_current_user_required),
) -> WorkflowTemplateListResponse:
    """返回统一的工作流模板列表，按发布时间倒序。

    Args:
        keyword: 模糊匹配模板 ID、版本与名称。
        access_type: 按接入方式过滤，api 或 smartaccess。
        source: 按来源过滤，如 web、smartaccess。
        user: 当前登录用户，由鉴权依赖注入。

    Returns:
        API 模板与 SmartAccess 模板合在一起的列表。
    """
    presented: list[dict] = []
    if access_type in (None, "", "api"):
        for item in get_workflow_canvas_service().list_templates(keyword=keyword):
            presented.append(_present_api_template(item))
    if access_type in (None, "", "smartaccess"):
        for item in get_smartaccess_service().list_templates(
            keyword=keyword,
            source=source,
        ):
            presented.append(_present_smartaccess_template(item))
    if source and access_type in (None, "", "api"):
        presented = [item for item in presented if item["source"] == source]
    presented.sort(key=lambda item: item["_sort_time"], reverse=True)
    for item in presented:
        item.pop("_sort_time", None)
    return WorkflowTemplateListResponse(items=presented)


@router.get(
    "/{template_id}/versions/{template_version}",
    response_model=WorkflowTemplateDetailResponse,
)
def get_workflow_template(
    template_id: str,
    template_version: str,
    user: dict = Depends(get_current_user_required),
) -> WorkflowTemplateDetailResponse:
    """读取 API 模板详情，含画布与工作流。

    Args:
        template_id: 模板 ID。
        template_version: 模板版本。
        user: 当前登录用户，由鉴权依赖注入。

    Returns:
        模板详情。
    """
    record = get_workflow_canvas_service().get_template(template_id, template_version)
    if record is None:
        raise HTTPException(status_code=404, detail="工作流模板不存在")
    return WorkflowTemplateDetailResponse.model_validate(record)


@router.delete("/{template_id}/versions/{template_version}")
def delete_workflow_template(
    template_id: str,
    template_version: str,
    user: dict = Depends(get_current_user_required),
    permission_service: DevicePermissionService = Depends(_get_permission_service),
) -> dict:
    """删除 API 模板版本，需要该设备的控制权限。

    Args:
        template_id: 模板 ID。
        template_version: 模板版本。
        user: 当前登录用户。
        permission_service: 设备权限服务。

    Returns:
        删除结果。
    """
    canvas_service = get_workflow_canvas_service()
    record = canvas_service.get_template(template_id, template_version)
    if record is None:
        raise HTTPException(status_code=404, detail="工作流模板不存在")
    permission_service.assert_control(user, [record.get("device_key")])
    canvas_service.delete_template(template_id, template_version)
    return {"detail": "模板已删除"}


def _present_api_template(record: dict) -> dict:
    """把 API 模板记录整理成统一列表项。

    Args:
        record: 模板记录。

    Returns:
        带 access_type 与排序键的列表项。
    """
    return {
        "access_type": "api",
        "source": record.get("source") or "web",
        "template_id": record.get("template_id", ""),
        "template_version": record.get("template_version", ""),
        "name": record.get("name", ""),
        "device_key": record.get("device_key", ""),
        "step_count": int(record.get("step_count") or 0),
        "status": record.get("status", "published"),
        "stale": bool(record.get("stale")),
        "remark": record.get("remark", ""),
        "published_by": record.get("published_by", ""),
        "published_at": format_datetime(record.get("published_at")),
        "_sort_time": str(record.get("published_at") or ""),
    }


def _present_smartaccess_template(item: dict) -> dict:
    """把 SmartAccess 模板整理成统一列表项。

    Args:
        item: SmartAccess 模板列表项。

    Returns:
        带 access_type 与排序键的列表项。
    """
    return {
        "access_type": "smartaccess",
        "source": item.get("source") or "smartaccess",
        "template_id": item.get("template_id", ""),
        "template_version": item.get("template_version", ""),
        "name": item.get("name", ""),
        "device_key": item.get("anchor_profile") or "",
        "source_device_id": item.get("source_device_id") or "",
        "step_count": int(item.get("step_count") or 0),
        "status": item.get("status", "published"),
        "stale": bool(item.get("stale")),
        "remark": item.get("remark", ""),
        "published_by": item.get("published_by", ""),
        "published_at": item.get("published_at") or "",
        "_sort_time": str(item.get("updated_at") or ""),
    }

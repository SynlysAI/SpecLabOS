"""API 设备画布编排接口。"""

from fastapi import APIRouter, Depends

from app.api.routes.workflows import _get_permission_service
from app.core.auth import get_current_user_required
from app.runtime import get_workflow_canvas_service
from app.schemas.workflow_canvas import (
    DeviceCanvasSaveRequest,
    DeviceCanvasValidateRequest,
    DeviceCanvasValidationResponse,
    WorkflowTemplateDetailResponse,
)
from app.services.device_permission_service import DevicePermissionService

router = APIRouter(prefix="/api/workflow-canvas", tags=["workflow-canvas"])


@router.post("/validate", response_model=DeviceCanvasValidationResponse)
def validate_canvas(
    payload: DeviceCanvasValidateRequest,
    user: dict = Depends(get_current_user_required),
) -> DeviceCanvasValidationResponse:
    """校验画布，不落库。

    Args:
        payload: 设备标识与画布 JSON。
        user: 当前登录用户，由鉴权依赖注入。

    Returns:
        校验结果。
    """
    return get_workflow_canvas_service().validate(payload.device_key, payload.graph)


@router.post("/save", response_model=WorkflowTemplateDetailResponse)
def save_canvas(
    payload: DeviceCanvasSaveRequest,
    user: dict = Depends(get_current_user_required),
    permission_service: DevicePermissionService = Depends(_get_permission_service),
) -> WorkflowTemplateDetailResponse:
    """校验并保存模板版本，overwrite 为 True 时同版本已存在则覆盖，需要该设备的控制权限。

    Args:
        payload: 模板标识、名称、画布 JSON 与是否覆盖同版本的标记。
        user: 当前登录用户，保存人取其用户名。
        permission_service: 设备权限服务。

    Returns:
        入库后的模板详情。
    """
    permission_service.assert_control(user, [payload.device_key])
    author = str(user.get("username") or "web")
    record = get_workflow_canvas_service().save(payload, author)
    return WorkflowTemplateDetailResponse.model_validate(record)

"""SmartAccess 画布编排接口。"""

from fastapi import APIRouter, Depends

from app.api.routes.smartaccess import (
    _build_smartaccess_device_key,
    _get_permission_service,
    require_smartaccess_auth,
)
from app.runtime import get_smartaccess_canvas_service
from app.schemas.smartaccess import SmartAccessTemplateDetailResponse
from app.schemas.smartaccess_canvas import (
    CanvasSaveRequest,
    CanvasValidateRequest,
    CanvasValidationResponse,
)
from app.services.device_permission_service import DevicePermissionService

router = APIRouter(
    prefix="/api/smartaccess/canvas",
    tags=["smartaccess-canvas"],
    dependencies=[Depends(require_smartaccess_auth)],
)


@router.post("/validate", response_model=CanvasValidationResponse)
def validate_canvas(payload: CanvasValidateRequest) -> CanvasValidationResponse:
    """校验画布，不落库。"""
    return get_smartaccess_canvas_service().validate(payload.device_id, payload.graph)


@router.post("/save", response_model=SmartAccessTemplateDetailResponse)
def save_canvas(
    payload: CanvasSaveRequest,
    auth_context: dict = Depends(require_smartaccess_auth),
    permission_service: DevicePermissionService = Depends(_get_permission_service),
) -> SmartAccessTemplateDetailResponse:
    """校验并保存云端创建的模板版本，overwrite 为 True 时同版本已存在则覆盖。"""
    user = auth_context.get("user")
    if auth_context.get("auth_type") == "user":
        permission_service.assert_control(
            user,
            [_build_smartaccess_device_key(payload.device_id)],
        )
    author = str((user or {}).get("username") or "web")
    record = get_smartaccess_canvas_service().save(payload, author)
    return SmartAccessTemplateDetailResponse.model_validate(record)

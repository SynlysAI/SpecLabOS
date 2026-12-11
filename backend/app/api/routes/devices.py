"""设备接口路由。"""

from pathlib import Path
from typing import Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response

from app.adapters.standard_api_adapter import TASK_SUCCESS_STATE, wait_for_task
from app.adapters.standard_api_client import StandardApiError
from app.adapters.standard_api_config import STANDARD_ADAPTER_TYPE, build_standard_client
from app.api.external_auth import caller_user
from app.core.auth import get_current_user_required
from app.core.config import get_settings
from app.devices.raman_device import _get_raman_endpoint, _request_raman
from app.core.mongo import get_database
from app.repositories.smartaccess_device_repository import SmartAccessDeviceRepository
from app.runtime import (
    get_device_permission_service,
    get_device_service,
    get_device_status_service,
    get_smartaccess_image_service,
    get_smartaccess_service,
)
from app.schemas.device import (
    CameraFocusRequest,
    DeviceActionField,
    DeviceActionItem,
    DeviceActionListResponse,
    DeviceItem,
    DeviceListResponse,
    DeviceTaskRunRequest,
)
from app.services.device_permission_service import DevicePermissionService
from app.services.device_catalog_service import build_device_catalog
from app.services.smartaccess_image_service import SMARTACCESS_IMAGE_STEM_PREFIX


router = APIRouter(prefix="/api/devices", tags=["devices"])
device_images_router = APIRouter(prefix="/api/device-images", tags=["device-images"])

_SUPPORTED_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".gif")


def _find_device_image(device_type: str) -> Path | None:
    """按设备类型查找图片文件。"""
    image_dir = Path(get_settings().device_images.image_dir)
    direct_candidate = image_dir / device_type
    if direct_candidate.suffix.lower() in _SUPPORTED_EXTENSIONS and direct_candidate.is_file():
        return direct_candidate
    for extension in _SUPPORTED_EXTENSIONS:
        candidate = image_dir / f"{device_type}{extension}"
        if candidate.is_file():
            return candidate
    return None


def _get_permission_service() -> DevicePermissionService:
    """获取设备权限服务单例。"""
    return get_device_permission_service()


def _resolve_permission(
    user: Optional[dict],
    device_key: str,
    service: DevicePermissionService,
) -> str:
    """根据当前用户计算对设备的权限等级。

    Args:
        user: 当前用户文档,未登录时为 None。
        device_key: 设备唯一标识。
        service: 设备权限服务实例。

    Returns:
        "control" 或 "read"。
    """
    if service.is_admin(user):
        return "control"
    if not user:
        return "read"
    if service._repository.has_access(user["user_id"], device_key):
        return "control"
    return "read"


@router.get("", response_model=DeviceListResponse)
def list_devices(
    refresh_status: bool = Query(default=False),
    include_smartaccess: bool = Query(default=True),
    user: Optional[dict] = Depends(caller_user),
    permission_service: DevicePermissionService = Depends(_get_permission_service),
) -> DeviceListResponse:
    """返回设备列表数据(含当前用户对每台设备的权限标记)。"""
    device_service = get_device_service()
    devices = device_service.list_devices(include_smartaccess=include_smartaccess)
    if refresh_status:
        get_device_status_service().refresh_devices(devices)
    items = []
    for device in devices:
        serialized_device = device_service.serialize_device(device)
        if not serialized_device.get("image_url") and _find_device_image(serialized_device["device_type"]) is not None:
            serialized_device["image_url"] = (
                f"/api/device-images/{serialized_device['device_type']}"
            )
        serialized_device["permission"] = _resolve_permission(
            user, serialized_device["key"], permission_service
        )
        items.append(DeviceItem(**serialized_device))
    return DeviceListResponse(items=items)


@router.get("/{device_key}", response_model=DeviceItem)
def get_device_detail(
    device_key: str,
    user: Optional[dict] = Depends(caller_user),
    permission_service: DevicePermissionService = Depends(_get_permission_service),
) -> DeviceItem:
    """返回单个设备详情(含权限标记)。"""
    device_service = get_device_service()
    device = device_service.get_device(device_key)
    if device is None:
        raise HTTPException(status_code=404, detail="设备不存在")
    serialized_device = device_service.serialize_device(device)
    if not serialized_device.get("image_url") and _find_device_image(serialized_device["device_type"]) is not None:
        serialized_device["image_url"] = (
            f"/api/device-images/{serialized_device['device_type']}"
        )
    serialized_device["permission"] = _resolve_permission(
        user, serialized_device["key"], permission_service
    )
    return DeviceItem(**serialized_device)


@router.delete("/{device_key}/access")
def cancel_device_access(
    device_key: str,
    user: dict = Depends(get_current_user_required),
    permission_service: DevicePermissionService = Depends(_get_permission_service),
) -> dict:
    """取消 SmartAccess 设备接入，并下线该设备已发布的流程。

    Args:
        device_key: 设备标识，SmartAccess 设备带 smartaccess: 前缀。
        user: 当前登录用户。
        permission_service: 设备权限服务。

    Returns:
        取消结果和已下线的流程数量。
    """
    permission_service.assert_control(user, [device_key])
    device_id = device_key.removeprefix("smartaccess:")
    if not device_id or device_id == device_key:
        raise HTTPException(status_code=400, detail="只有 SmartAccess 接入设备可以取消接入")
    removed = SmartAccessDeviceRepository(get_database()).delete_device(device_id)
    unpublished = get_smartaccess_service().unpublish_device(device_id)
    if not removed and unpublished == 0:
        raise HTTPException(status_code=404, detail="设备接入记录不存在")
    return {
        "detail": "设备已取消接入",
        "device_id": device_id,
        "unpublished_templates": unpublished,
    }


@router.post("/{device_key}/refresh-status", response_model=DeviceItem)
def refresh_device_status(
    device_key: str,
    user: dict = Depends(get_current_user_required),
    permission_service: DevicePermissionService = Depends(_get_permission_service),
) -> DeviceItem:
    """刷新并返回单个设备状态(需 control 权限)。"""
    permission_service.assert_control(user, [device_key])
    device_service = get_device_service()
    device = device_service.get_device(device_key)
    if device is None:
        raise HTTPException(status_code=404, detail="设备不存在")
    get_device_status_service().refresh_device(device)
    serialized_device = device_service.serialize_device(device)
    if not serialized_device.get("image_url") and _find_device_image(serialized_device["device_type"]) is not None:
        serialized_device["image_url"] = (
            f"/api/device-images/{serialized_device['device_type']}"
        )
    return DeviceItem(**serialized_device)


@router.get("/{device_key}/actions", response_model=DeviceActionListResponse)
def list_device_actions(device_key: str) -> DeviceActionListResponse:
    """返回指定设备支持的动作声明。"""
    device_service = get_device_service()
    device = device_service.get_device(device_key)
    if device is None:
        raise HTTPException(status_code=404, detail="设备不存在")
    items = []
    for action in device_service.list_actions(device_key):
        serialized_action = device_service.serialize_action(action)
        items.append(
            DeviceActionItem(
                action_key=serialized_action["action_key"],
                name=serialized_action["name"],
                description=serialized_action["description"],
                step_mode=serialized_action["step_mode"],
                parameter_schema=[
                    DeviceActionField(**field)
                    for field in serialized_action["parameter_schema"]
                ],
            )
        )
    return DeviceActionListResponse(items=items)


TASK_RUN_POLL_INTERVAL_SECONDS = 1.0
TASK_RUN_TIMEOUT_MESSAGE_PREFIX = "等待设备任务完成超时"


@router.post("/{device_key}/tasks/run")
def run_device_task(
    device_key: str,
    payload: DeviceTaskRunRequest,
    user: dict = Depends(get_current_user_required),
    permission_service: DevicePermissionService = Depends(_get_permission_service),
) -> dict:
    """同步执行一个任务到结束并返回结果，例如采集表单里的「镜头对焦」。

    设备侧的接口细节都在设备网关或设备自己的标准接口里，平台只认任务类型与参数。

    Args:
        device_key: 设备标识。
        payload: 任务类型、任务参数与最长等待秒数。
        user: 当前登录用户。
        permission_service: 设备权限服务。

    Returns:
        含 task_id、status、result 的字典，result 是任务结果的数据部分。

    Raises:
        HTTPException: 等待超时返回 504；任务失败或取结果失败返回 502。
    """
    permission_service.assert_control(user, [device_key])
    device = get_device_service().get_device(device_key)
    if device is None:
        raise HTTPException(status_code=404, detail="设备不存在")
    if device.adapter_type != STANDARD_ADAPTER_TYPE:
        raise HTTPException(
            status_code=400,
            detail="该设备不是标准接口设备，不能通过任务接口执行",
        )
    try:
        client = build_standard_client(device_key)
    except StandardApiError as exc:
        raise HTTPException(status_code=400, detail=exc.message) from exc
    try:
        task = client.create_task(
            {
                "client_task_id": f"ui-{uuid4().hex[:12]}",
                "task_type": payload.task_type,
                "params": payload.params,
                "auto_start": True,
                "remark": f"界面直接执行：{user.get('username') or 'web'}",
            }
        )
        task_id = str(task.get("task_id") or "")
        if not task_id:
            raise HTTPException(status_code=502, detail="设备没有返回任务 ID")
        final = wait_for_task(
            client,
            task_id,
            poll_interval_seconds=TASK_RUN_POLL_INTERVAL_SECONDS,
            timeout_seconds=payload.timeout_seconds,
            stop_on_timeout=True,
        )
    except StandardApiError as exc:
        timed_out = exc.message.startswith(TASK_RUN_TIMEOUT_MESSAGE_PREFIX)
        raise HTTPException(
            status_code=504 if timed_out else 502, detail=exc.message
        ) from exc
    status = str(final.get("status") or "").upper()
    if status != TASK_SUCCESS_STATE:
        error = final.get("error")
        reason = error.get("message") if isinstance(error, dict) else str(error or "")
        raise HTTPException(status_code=502, detail=f"任务{status}：{reason or status}")
    result: dict = {}
    if final.get("result_ready"):
        try:
            results = client.get_task_results(task_id)
        except StandardApiError as exc:
            raise HTTPException(
                status_code=502,
                detail=f"任务已完成，但取结果失败：{exc.message}",
            ) from exc
        result = results.get("data", results) if isinstance(results, dict) else {}
    return {"task_id": task_id, "status": status, "result": result}


@router.get("/{device_key}/catalog")
def get_device_catalog(
    device_key: str,
    user: dict = Depends(get_current_user_required),
) -> dict:
    """返回设备的画布能力目录：能力、任务类型与目录版本。

    标准接口设备的目录要连设备读信息，必须登录后才能调用。

    Args:
        device_key: 设备标识。
        user: 当前登录用户，由鉴权依赖注入。
    """
    catalog = build_device_catalog(device_key)
    if catalog is None:
        raise HTTPException(status_code=404, detail="设备不存在")
    return catalog


@router.post("/{device_key}/camera-focus")
def execute_camera_focus(
    device_key: str,
    payload: CameraFocusRequest,
    user: dict = Depends(get_current_user_required),
    permission_service: DevicePermissionService = Depends(_get_permission_service),
):
    """执行 Raman 设备镜头自动对焦(需 control 权限)。"""
    permission_service.assert_control(user, [device_key])
    settings = get_settings()
    try:
        return _request_raman(
            "POST",
            _get_raman_endpoint("capture"),
            "/raman/jy/camera",
            payload={
                "rt": payload.rt,
                "rb": payload.rb,
                "s": payload.s,
                "method": 0,
            },
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"镜头对焦请求失败: {exc}")


@device_images_router.get("/{device_type}")
def get_device_image(device_type: str, v: str = Query(default="")):
    """返回指定设备类型的图片资源。

    SmartAccess 执行端上传的设备展示图与视图截图存放在对象存储，
    按存储名反查后读出；内置设备类型图仍从本地图片目录读取。

    Args:
        device_type: 设备类型，或 SmartAccess 上传图的存储名（不含扩展名）。
        v: 图片内容哈希前缀；带上时允许浏览器长期缓存。
    """
    if device_type.startswith(SMARTACCESS_IMAGE_STEM_PREFIX):
        image = get_smartaccess_image_service().read_image(device_type)
        if image is None:
            raise HTTPException(status_code=404, detail="设备图片不存在")
        content, content_type = image
        headers = {"ETag": f'"{v}"'} if v else None
        if v:
            headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return Response(content=content, media_type=content_type, headers=headers)

    image_path = _find_device_image(device_type)
    if image_path is None:
        raise HTTPException(status_code=404, detail="设备图片不存在")
    return FileResponse(path=image_path)

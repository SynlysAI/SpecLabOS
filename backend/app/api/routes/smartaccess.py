"""SmartAccess 集成接口。"""

import logging

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    UploadFile,
    status,
)

from app.core.auth import parse_access_token
from app.core.config import get_settings
from app.core.mongo import get_database
from app.repositories.identity_repository import UserRepository
from app.repositories.smartaccess_device_repository import SmartAccessDeviceRepository
from app.runtime import (
    get_device_permission_service,
    get_smartaccess_image_service,
    get_smartaccess_node_service,
    get_smartaccess_service,
)
from app.schemas.smartaccess import (
    SmartAccessDeviceDetailResponse,
    SmartAccessDeviceItem,
    SmartAccessDeviceListResponse,
    SmartAccessDeviceImageResponse,
    SmartAccessDeviceSyncRequest,
    SmartAccessNodeHeartbeatRequest,
    SmartAccessNodeItem,
    SmartAccessNodeListResponse,
    SmartAccessNodeRegisterRequest,
    SmartAccessRunCreateRequest,
    SmartAccessRunCreateResponse,
    SmartAccessRunEventRequest,
    SmartAccessRunListResponse,
    SmartAccessTemplateDetailResponse,
    SmartAccessTemplateItem,
    SmartAccessTemplateListResponse,
    SmartAccessTemplatePublishRequest,
    SmartAccessViewImageResponse,
)
from app.services.device_permission_service import DevicePermissionService
from app.services.smartaccess_image_service import (
    MAX_IMAGE_BYTES,
    MAX_VIEW_IMAGE_BYTES,
)


SMARTACCESS_DEVICE_PREFIX = "smartaccess:"

logger = logging.getLogger(__name__)


def require_smartaccess_auth(
    authorization: str | None = Header(default=None),
) -> dict:
    """校验 SmartAccess 接口认证，支持 API Token 或用户 Token。

    Args:
        authorization: HTTP Authorization 请求头。

    Returns:
        认证上下文字典，包含认证类型与当前用户信息。
    """
    settings = get_settings()
    # 同时接受 smartaccess 专属令牌与外部平台统一 API 令牌,
    # 便于执行端只维护 SPECLABOS_API_KEY 一个静态令牌即可接入。
    api_tokens = {
        token for token in (
            settings.smartaccess.api_token,
            settings.external_api.api_token,
        ) if token
    }
    auth_enabled = getattr(getattr(settings, "auth", None), "enabled", True)
    # auth.enabled=False 表示本地/测试环境显式免认证；生产配置令牌仍走下方校验。
    if not auth_enabled:
        return {
            "auth_type": "dev",
            "user": {
                "user_id": "dev_admin",
                "username": "dev_admin",
                "role": "admin",
                "status": "active",
            },
        }

    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="未提供认证信息。",
        )

    # 优先校验 API Token（供外部调用）
    if authorization in {f"Bearer {token}" for token in api_tokens}:
        return {"auth_type": "api_token", "user": None}

    # 其次校验用户 Token（供前端调用）
    token = authorization[7:] if authorization.startswith("Bearer ") else None
    payload = parse_access_token(token) if token else None
    if payload:
        user = UserRepository.find_by_user_id(payload["sub"])
        if user and user.get("status") == "active":
            return {"auth_type": "user", "user": user}

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="认证信息无效。",
    )


def _get_permission_service() -> DevicePermissionService:
    """获取设备权限服务单例。"""
    return get_device_permission_service()


def _build_smartaccess_device_key(target_device_id: str) -> str:
    """构造 SmartAccess 虚拟设备权限标识。

    Args:
        target_device_id: SmartAccess 目标设备标识。

    Returns:
        用于设备权限表校验的虚拟设备标识。
    """
    if target_device_id.startswith(SMARTACCESS_DEVICE_PREFIX):
        return target_device_id
    return f"{SMARTACCESS_DEVICE_PREFIX}{target_device_id}"


def _resolve_template_device_key(payload: SmartAccessTemplatePublishRequest) -> str:
    """解析模板发布对应的 SmartAccess 虚拟设备权限标识。

    Args:
        payload: SmartAccess 模板发布请求。

    Returns:
        用于设备权限表校验和授权的虚拟设备标识。
    """
    device_id = (
        payload.source_device_id
        or payload.anchor_profile
        or payload.template_id
        or ""
    )
    return _build_smartaccess_device_key(device_id) if device_id else ""


def _grant_first_publisher_control(
    payload: SmartAccessTemplatePublishRequest,
    auth_context: dict,
    permission_service: DevicePermissionService,
) -> None:
    """普通用户首次发布 SmartAccess 设备时自动获得控制权限。

    Args:
        payload: SmartAccess 模板发布请求。
        auth_context: SmartAccess 接口认证上下文。
        permission_service: 设备权限服务。
    """
    user = _resolve_publish_user(payload, auth_context)
    if user is None or permission_service.is_admin(user):
        return

    device_key = _resolve_template_device_key(payload)
    if not device_key:
        return
    if permission_service.list_grants_by_device(device_key):
        return
    permission_service.grant(user["user_id"], device_key, user["user_id"])


def _anchor_view_ids(anchors: dict | None) -> list[str]:
    """提取锚点配置里的全部视图 ID。

    旧版单视图配置没有 views 时，只要有锚点就视为 main 视图。

    Args:
        anchors: 设备锚点配置。

    Returns:
        视图 ID 列表。
    """
    if not isinstance(anchors, dict):
        return []
    views = [item for item in (anchors.get("views") or []) if isinstance(item, dict)]
    view_ids = [str(item.get("view_id") or "").strip() for item in views]
    view_ids = [view_id for view_id in view_ids if view_id]
    if not view_ids and anchors.get("anchors"):
        return ["main"]
    return view_ids


def _resolve_publish_user(payload: SmartAccessTemplatePublishRequest, auth_context: dict) -> dict | None:
    """解析发布模板的用户。

    用户令牌认证时从认证上下文取发布人；静态 API 令牌认证时回退到
    payload 中的 ``published_by`` 用户名查找，兼容执行端统一使用静态令牌的场景。

    Args:
        payload: SmartAccess 模板发布请求。
        auth_context: SmartAccess 接口认证上下文。

    Returns:
        发布用户文档；无法确定发布人时返回 None。
    """
    if auth_context.get("auth_type") == "user":
        return auth_context.get("user")
    published_by = str(payload.published_by or "").strip()
    if not published_by or published_by == "smartaccess":
        return None
    user = UserRepository.find_by_username(published_by)
    if user and user.get("status") == "active":
        return user
    return None


router = APIRouter(
    prefix="/api/smartaccess",
    tags=["smartaccess"],
    dependencies=[Depends(require_smartaccess_auth)],
)


@router.post("/templates/publish", response_model=SmartAccessTemplateDetailResponse)
def publish_template(
    payload: SmartAccessTemplatePublishRequest,
    auth_context: dict = Depends(require_smartaccess_auth),
    permission_service: DevicePermissionService = Depends(_get_permission_service),
) -> SmartAccessTemplateDetailResponse:
    """发布 SmartAccess 模板。"""
    template = get_smartaccess_service().publish_template(payload)
    _grant_first_publisher_control(payload, auth_context, permission_service)
    return SmartAccessTemplateDetailResponse.model_validate(template)


@router.get("/templates", response_model=SmartAccessTemplateListResponse)
def list_templates(
    keyword: str | None = Query(default=None),
    device_id: str | None = Query(default=None),
    source_device_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    source: str | None = Query(default=None),
) -> SmartAccessTemplateListResponse:
    """查询 SmartAccess 模板列表。"""
    records = get_smartaccess_service().list_templates(
        keyword,
        device_id,
        source_device_id,
        status,
        source,
    )
    return SmartAccessTemplateListResponse(
        items=[SmartAccessTemplateItem.model_validate(item) for item in records]
    )


@router.get(
    "/templates/{template_id}/versions/{template_version}",
    response_model=SmartAccessTemplateDetailResponse,
)
def get_template(
    template_id: str,
    template_version: str,
    source_device_id: str | None = Query(default=None),
) -> SmartAccessTemplateDetailResponse:
    """读取 SmartAccess 模板详情。"""
    return SmartAccessTemplateDetailResponse.model_validate(
        get_smartaccess_service().get_template(
            template_id,
            template_version,
            source_device_id,
        )
    )


@router.delete("/templates/{template_id}/versions/{template_version}")
def delete_template(
    template_id: str,
    template_version: str,
    source_device_id: str | None = Query(default=None),
) -> dict:
    """删除 SmartAccess 模板。"""
    get_smartaccess_service().delete_template(
        template_id,
        template_version,
        source_device_id,
    )
    return {"detail": "模板已删除"}


@router.post("/devices/sync")
def sync_device(payload: SmartAccessDeviceSyncRequest) -> dict:
    """接收设备接入页同步的仪器档案。

    Args:
        payload: 仪器设备 ID、所属执行端和窗口标题。

    Returns:
        已保存的设备记录。
    """
    device_id = payload.device_id.strip()
    node_id = payload.node_id.strip()
    if not device_id or not node_id:
        raise HTTPException(status_code=400, detail="device_id 和 node_id 不能为空")
    repository = SmartAccessDeviceRepository(get_database())
    record = repository.upsert_device(
        device_id,
        node_id,
        name=payload.name.strip(),
        window_title=payload.window_title.strip(),
        published_by=payload.published_by.strip() or "smartaccess",
        anchors_revision=payload.anchors_revision.strip(),
        anchors=payload.anchors,
    )
    if payload.anchors is not None:
        # 站端删掉的视图，平台同步清掉对应截图，避免画布残留已不存在的视图预览；
        # 清理失败不影响设备档案本身已同步成功
        try:
            pruned = get_smartaccess_image_service().prune_view_images(
                device_id,
                _anchor_view_ids(payload.anchors),
            )
        except Exception as exc:  # noqa: BLE001 - 截图清理失败不应让设备同步失败
            logger.warning("清理设备 %s 的过期视图截图失败: %s", device_id, exc)
        else:
            if pruned:
                logger.info("设备 %s 已清理 %d 个过期视图截图", device_id, pruned)
    return record


@router.get("/devices", response_model=SmartAccessDeviceListResponse)
def list_devices() -> SmartAccessDeviceListResponse:
    """列出 SmartAccess 接入的设备及其锚点发布状态。"""
    repository = SmartAccessDeviceRepository(get_database())
    records = sorted(
        repository.list_devices(),
        key=lambda item: str(item.get("name") or item.get("device_id") or ""),
    )
    image_urls = get_smartaccess_image_service().list_image_urls()
    return SmartAccessDeviceListResponse(
        items=[
            SmartAccessDeviceItem.model_validate(
                {**item, "image_url": image_urls.get(str(item.get("device_id") or ""), "")}
            )
            for item in records
        ]
    )


@router.get("/devices/{device_id}", response_model=SmartAccessDeviceDetailResponse)
def get_device(device_id: str) -> SmartAccessDeviceDetailResponse:
    """读取一台 SmartAccess 接入的设备，含锚点配置与各视图截图地址。"""
    repository = SmartAccessDeviceRepository(get_database())
    record = repository.get_device(device_id)
    if record is None:
        raise HTTPException(status_code=404, detail="SmartAccess 设备不存在")
    image_service = get_smartaccess_image_service()
    return SmartAccessDeviceDetailResponse.model_validate(
        {
            **record,
            "image_url": image_service.get_image_url(device_id),
            "view_images": image_service.list_view_image_urls(device_id),
        }
    )


@router.post(
    "/devices/{device_id}/view-images",
    response_model=SmartAccessViewImageResponse,
)
def upload_view_image(
    device_id: str,
    file: UploadFile = File(...),
    view_id: str = Form(...),
    anchors_revision: str = Form(default=""),
) -> SmartAccessViewImageResponse:
    """接收执行端上传的视图校准截图。

    截图与锚点区域共用同一参考系，画布编排时据此叠加显示锚点位置。

    Args:
        device_id: 仪器设备 ID。
        file: 视图截图文件。
        view_id: 视图 ID。
        anchors_revision: 截图对应的锚点配置版本号。

    Returns:
        视图截图记录及访问地址。
    """
    content = file.file.read(MAX_VIEW_IMAGE_BYTES + 1)
    record = get_smartaccess_image_service().save_view_image(
        device_id,
        view_id,
        file.filename or "",
        file.content_type or "",
        content,
        anchors_revision=anchors_revision.strip(),
    )
    return SmartAccessViewImageResponse(
        device_id=record.get("device_id", ""),
        view_id=record.get("view_id", ""),
        image_url=record.get("image_url", ""),
        anchors_revision=record.get("anchors_revision", ""),
        updated_at=record.get("updated_at", ""),
        sha256=record.get("sha256", ""),
    )


@router.post("/device-images", response_model=SmartAccessDeviceImageResponse)
def upload_device_image(
    file: UploadFile = File(...),
    source_device_id: str = Form(...),
) -> SmartAccessDeviceImageResponse:
    """接收执行端上传的设备图片。

    Args:
        file: 设备图片文件。
        source_device_id: 上传图片的执行端 ID。

    Returns:
        设备图片记录及访问地址。
    """
    content = file.file.read(MAX_IMAGE_BYTES + 1)
    record = get_smartaccess_image_service().save_image(
        source_device_id,
        file.filename or "",
        file.content_type or "",
        content,
    )
    return SmartAccessDeviceImageResponse(
        source_device_id=record.get("source_device_id", ""),
        image_url=record.get("image_url", ""),
        updated_at=record.get("updated_at", ""),
        sha256=record.get("sha256", ""),
    )


@router.post("/runs", response_model=SmartAccessRunCreateResponse)
def create_run(
    payload: SmartAccessRunCreateRequest,
    auth_context: dict = Depends(require_smartaccess_auth),
    permission_service: DevicePermissionService = Depends(_get_permission_service),
) -> SmartAccessRunCreateResponse:
    """创建 SmartAccess 远程运行。"""
    if auth_context.get("auth_type") == "user":
        permission_service.assert_control(
            auth_context.get("user"),
            [_build_smartaccess_device_key(payload.target_device_id)],
        )
    run = get_smartaccess_service().create_run(payload)
    return SmartAccessRunCreateResponse(
        run_id=run["run_id"],
        status=run["status"],
    )


@router.get("/runs", response_model=SmartAccessRunListResponse)
def list_runs(
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> SmartAccessRunListResponse:
    """查询 SmartAccess 运行列表。"""
    records = get_smartaccess_service().list_runs()
    if keyword:
        needle = keyword.lower()
        records = [
            item for item in records
            if needle in item.get("run_id", "").lower()
            or needle in item.get("workflow_name", "").lower()
        ]
    if status:
        records = [item for item in records if item.get("status") == status]
    return SmartAccessRunListResponse(items=records)


@router.get("/runs/{run_id}")
def get_run(run_id: str) -> dict:
    """读取 SmartAccess 运行详情。"""
    return get_smartaccess_service().get_run(run_id)


@router.post("/runs/{run_id}/events")
def append_event(run_id: str, payload: SmartAccessRunEventRequest) -> dict:
    """接收 SmartAccess 运行事件。"""
    event = get_smartaccess_service().append_event(run_id, payload)
    return {
        "event_id": event.get("event_id", ""),
        "run_id": event.get("run_id", ""),
        "event_type": event.get("event_type", ""),
        "step_id": event.get("step_id", ""),
        "step_index": event.get("step_index"),
        "status": event.get("status", ""),
        "payload": event.get("payload", {}),
        "created_at": event.get("created_at", ""),
    }


@router.post("/runs/{run_id}/data-bindings")
def bind_run_data_file(run_id: str, payload: dict) -> dict:
    """人工确认把数据文件绑定到 SmartAccess 运行。"""
    file_id = str(payload.get("file_id") or "").strip()
    if not file_id:
        raise HTTPException(status_code=400, detail="file_id 不能为空")
    record = get_smartaccess_service().bind_data_file(run_id, file_id)
    return {
        "run_id": run_id,
        "file_id": record.get("file_id", ""),
        "bound": record.get("bound", False),
        "detail": "数据文件已绑定到运行",
    }


@router.delete("/runs/{run_id}/data-bindings/{file_id}")
def unbind_run_data_file(run_id: str, file_id: str) -> dict:
    """解除数据文件与 SmartAccess 运行的绑定。"""
    record = get_smartaccess_service().unbind_data_file(run_id, file_id)
    return {
        "run_id": run_id,
        "file_id": record.get("file_id", ""),
        "bound": record.get("bound", False),
        "detail": "数据文件已解除绑定",
    }


@router.post("/nodes/heartbeat")
def receive_node_heartbeat(payload: SmartAccessNodeHeartbeatRequest) -> dict:
    """接收 SmartAccess 执行端心跳上报。"""
    record = get_smartaccess_node_service().receive_heartbeat(
        payload.node_id,
        device_info=payload.device_info,
        heartbeat_interval_seconds=payload.heartbeat_interval_seconds,
    )
    return {
        "status": "ok",
        "node_id": record.get("node_id", payload.node_id),
        "node_status": record.get("status", "online"),
    }


@router.post("/nodes/register")
def register_node(payload: SmartAccessNodeRegisterRequest) -> dict:
    """注册并校验 SmartAccess 执行端节点身份。"""

    result = get_smartaccess_node_service().register_node(
        payload.node_id,
        machine_fingerprint=payload.machine_fingerprint,
        device_info=payload.device_info,
    )
    if result.get("conflict"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "SMARTACCESS_DEVICE_ID 已被另一台电脑注册",
                **result,
            },
        )
    return result


@router.get("/nodes", response_model=SmartAccessNodeListResponse)
def list_nodes() -> SmartAccessNodeListResponse:
    """查询 SmartAccess 执行端节点列表及在线状态。"""
    items = get_smartaccess_node_service().list_nodes()
    return SmartAccessNodeListResponse(
        items=[SmartAccessNodeItem.model_validate(item) for item in items]
    )

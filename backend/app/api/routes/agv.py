"""AGV 接口：工站群查询、转运下发与取消，以及调度系统的回调入口。"""

import hmac
import logging
import os

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from app.agv.service import AgvRequestError, to_wire
from app.core.auth import get_current_user_required
from app.runtime import (
    get_agv_transport_service,
    get_device_permission_service,
    get_station_group_registry,
)
from app.schemas.agv import AgvTransportRunRequest
from app.services.device_permission_service import DevicePermissionService

logger = logging.getLogger(__name__)

# 平台用户调用的接口，需要登录
router = APIRouter(prefix="/api/agv", tags=["agv"])
# 调度系统回调的入口，不走平台登录
callback_router = APIRouter(tags=["agv-callbacks"], include_in_schema=False)
# 回调共享密钥所在的请求头
CALLBACK_TOKEN_HEADER = "X-AGV-Token"


def _get_permission_service() -> DevicePermissionService:
    """获取设备权限服务单例。"""
    return get_device_permission_service()


@router.get("/station-groups")
def list_station_groups(
    user: dict = Depends(get_current_user_required),
) -> dict:
    """返回工站群配置：工站、取送点、小车与它们的实时状态。

    Args:
        user: 当前登录用户，由鉴权依赖注入。

    Returns:
        工站群列表。
    """
    return {"items": to_wire(get_agv_transport_service().describe_groups())}


@router.post("/transports")
def run_agv_transport(
    payload: AgvTransportRunRequest,
    user: dict = Depends(get_current_user_required),
    permission_service: DevicePermissionService = Depends(_get_permission_service),
) -> dict:
    """下发一次 AGV 转运：从起点工站送到终点工站。

    Args:
        payload: 工站群、起终点工站、转运动作与超时等。
        user: 当前登录用户。
        permission_service: 设备权限服务。

    Returns:
        转运记录，后续用转运编号查询进度。

    Raises:
        HTTPException: 参数不合法（400）、工站群不存在（404）、没有权限（403），
            或调度系统没有受理（502）。
    """
    service = get_agv_transport_service()
    permission_service.assert_control(
        user,
        [key for key in (payload.source_station, payload.target_station) if key],
    )
    try:
        transport = service.create_transport(
            group_id=payload.group_id,
            source_station=payload.source_station,
            target_station=payload.target_station,
            action=payload.action,
            owner=payload.owner,
            sample_id=payload.sample_id,
            carrier_id=payload.carrier_id,
            timeout_seconds=payload.timeout_seconds,
            ref=payload.ref,
            vendor_params=payload.vendor_params,
            created_by=str(user.get("username") or ""),
        )
        return to_wire(transport)
    except AgvRequestError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/transports")
def list_agv_transports(
    group_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    user: dict = Depends(get_current_user_required),
) -> dict:
    """列出转运记录，最新的在前。

    Args:
        group_id: 按工站群过滤。
        status: 按状态过滤。
        limit: 最多返回的条数。
        user: 当前登录用户，由鉴权依赖注入。

    Returns:
        转运记录列表。
    """
    items = get_agv_transport_service().list_transports(
        group_id=group_id, status=status, limit=limit
    )
    return {"items": to_wire(items)}


@router.get("/transports/{transport_id}")
def get_agv_transport(
    transport_id: str,
    user: dict = Depends(get_current_user_required),
) -> dict:
    """读取一条转运记录，含状态、告警与事件流水。

    Args:
        transport_id: 转运编号。
        user: 当前登录用户，由鉴权依赖注入。

    Returns:
        转运记录。

    Raises:
        HTTPException: 转运不存在时抛 404。
    """
    transport = get_agv_transport_service().get_transport(transport_id)
    if transport is None:
        raise HTTPException(status_code=404, detail="转运不存在")
    return to_wire(transport)


@router.post("/transports/{transport_id}/cancel")
def cancel_agv_transport(
    transport_id: str,
    user: dict = Depends(get_current_user_required),
    permission_service: DevicePermissionService = Depends(_get_permission_service),
) -> dict:
    """取消一次转运，需要起终点工站的控制权限。

    Args:
        transport_id: 转运编号。
        user: 当前登录用户。
        permission_service: 设备权限服务。

    Returns:
        取消后的转运记录。

    Raises:
        HTTPException: 转运不存在（404）、没有权限（403）。
    """
    service = get_agv_transport_service()
    transport = service.get_transport(transport_id)
    if transport is None:
        raise HTTPException(status_code=404, detail="转运不存在")
    permission_service.assert_control(
        user,
        [
            key
            for key in (transport.get("source_station"), transport.get("target_station"))
            if key
        ],
    )
    try:
        return to_wire(service.cancel_transport(transport_id))
    except AgvRequestError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@callback_router.post("/api/agv/callbacks/{group_id}/{action}")
async def agv_callback_with_group(
    request: Request,
    group_id: str,
    action: str,
) -> JSONResponse:
    """调度系统回调入口，地址里带工站群标识。

    Args:
        request: 回调请求。
        group_id: 工站群标识。
        action: 回调接口名。

    Returns:
        按调度系统格式的响应。
    """
    return await _handle_callback(request, group_id, action)


@callback_router.post("/api/v1/xinsong/{action}")
async def agv_callback_vendor_path(
    request: Request,
    action: str,
    group_id: str | None = Query(default=None),
) -> JSONResponse:
    """按新松文档里的原始路径接收回调，工站群靠地址参数或自动推断。

    调度系统只能配一个基础地址时用这个入口；配了多个工站群又推断不出来时返回失败。

    Args:
        request: 回调请求。
        action: 回调接口名。
        group_id: 可选的工站群标识，写在地址参数里。

    Returns:
        按调度系统格式的响应。
    """
    return await _handle_callback(request, group_id or "", action)


async def _handle_callback(request: Request, group_id: str, action: str) -> JSONResponse:
    """解析回调请求并交给转运服务处理。

    Args:
        request: 回调请求。
        group_id: 工站群标识，为空时自动推断。
        action: 回调接口名。

    Returns:
        按调度系统格式的响应。
    """
    try:
        payload = await request.json()
    except Exception:  # noqa: BLE001 - 请求体不是 JSON 时按空内容处理
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    service = get_agv_transport_service()
    registry = get_station_group_registry()
    registry.ensure_loaded()
    resolved = group_id or service.resolve_callback_group(action, payload) or ""
    group = registry.get(resolved)
    if group is None:
        logger.warning("收到调度系统回调 %s，但无法确定工站群：%r", action, payload)
        return JSONResponse(_callback_reply(False, "无法确定工站群"))
    token_env = str(group.scheduler.callback_token_env or "").strip()
    if token_env:
        expected = os.environ.get(token_env, "").strip()
        presented = str(request.headers.get(CALLBACK_TOKEN_HEADER) or "")
        if not expected or not hmac.compare_digest(expected, presented):
            return JSONResponse(_callback_reply(False, "回调密钥不正确"), status_code=401)
    return JSONResponse(service.handle_callback(resolved, action, payload))


def _callback_reply(ok: bool, message: str) -> dict:
    """构造回调失败时的响应体。

    Args:
        ok: 是否成功。
        message: 说明。

    Returns:
        按调度系统格式的响应体。
    """
    return {"ErrMsg": message, "Result": "true" if ok else "false", "data": {}}

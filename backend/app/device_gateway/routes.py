"""标准接口路由：每台设备一个路由器，以及放进设备清单的条目。"""

import logging
from typing import Any, Callable
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, Query, Response

from app.device_gateway.device_base import Device
from app.device_gateway.envelope import ApiError, now_text, ok
from app.device_gateway.errors import DeviceError, DeviceUnreachable
from app.device_gateway.loader import LoadedDevice
from app.device_gateway.tasks import TaskError, TaskManager

logger = logging.getLogger(__name__)

MAX_PAGE_SIZE = 100
DEFAULT_PAGE_SIZE = 20
DEVICE_STATES = ("IDLE", "BUSY", "MAINTENANCE", "ERROR")


def device_router(
    device: Device,
    manager: TaskManager,
    require_token: Callable,
) -> APIRouter:
    """为一台设备建标准接口路由。

    路径与取值见 SLS-PR-01 第 4 章；暂停、继续、任务删除、方法模板这次没有实现，
    按标准对未声明的动作返回 41001。

    Args:
        device: 设备。
        manager: 任务管理器。
        require_token: 鉴权依赖。

    Returns:
        前缀是 /devices/{device_id}/api/v1 的路由器。
    """
    router = APIRouter(
        prefix=f"/devices/{device.device_id}/api/v1",
        tags=[device.device_id],
        dependencies=[Depends(require_token)],
    )

    @router.get("/device/info")
    def get_device_info() -> dict:
        """返回设备信息与能力声明。"""
        return ok(_call_device(device, "读取设备信息", device.get_info))

    @router.get("/device/status")
    def get_device_status() -> dict:
        """返回设备实时工作状态。"""
        return ok(_device_status(device, manager))

    @router.post("/tasks")
    def create_task(payload: dict = Body(...)) -> dict:
        """校验并创建任务。"""
        return ok(_call(manager.create_task, device, payload))

    @router.get("/tasks")
    def list_tasks(
        status: str | None = None,
        task_type: str | None = None,
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    ) -> dict:
        """分页列出任务，可按状态与任务类型过滤。"""
        items, total = _call(
            manager.list_tasks,
            device,
            status=status,
            task_type=task_type,
            page=page,
            page_size=page_size,
        )
        return ok({"items": items, "page": page, "page_size": page_size, "total": total})

    @router.get("/tasks/{task_id}")
    def get_task(task_id: str) -> dict:
        """返回任务详情。"""
        return ok(_call(manager.get_task, device, task_id))

    @router.post("/tasks/{task_id}/start")
    def start_task(task_id: str) -> dict:
        """启动任务。"""
        return ok(_call(manager.start_task, device, task_id))

    @router.post("/tasks/{task_id}/stop")
    def stop_task(task_id: str) -> dict:
        """停止任务。"""
        return ok(_call(manager.stop_task, device, task_id))

    @router.post("/tasks/{task_id}/pause")
    def pause_task(task_id: str) -> dict:
        """暂停任务：这次没有实现，按标准返回 41001。"""
        raise ApiError("设备不支持该能力：暂停任务", code=41001)

    @router.post("/tasks/{task_id}/resume")
    def resume_task(task_id: str) -> dict:
        """继续任务：这次没有实现，按标准返回 41001。"""
        raise ApiError("设备不支持该能力：继续任务", code=41001)

    @router.delete("/tasks/{task_id}")
    def delete_task(task_id: str) -> dict:
        """删除任务：这次没有实现，按标准返回 41001。"""
        raise ApiError("设备不支持该能力：删除任务", code=41001)

    @router.get("/methods")
    def list_methods() -> dict:
        """方法模板：这次没有实现，按标准返回 41001。"""
        raise ApiError("设备不支持该能力：方法模板", code=41001)

    @router.get("/tasks/{task_id}/results")
    def get_results(task_id: str) -> dict:
        """返回任务结果；未就绪时返回 40901。"""
        return ok(_call(manager.get_results, device, task_id))

    @router.get("/tasks/{task_id}/files")
    def list_files(task_id: str) -> dict:
        """列出任务的结果文件。"""
        task = _call(manager.get_task, device, task_id)
        items = _call(manager.list_files, device, task)
        return ok({"items": items, "page": 1, "page_size": len(items), "total": len(items)})

    @router.get("/tasks/{task_id}/files/{file_id}/download")
    def download_file(task_id: str, file_id: str) -> Response:
        """下载一个结果文件，返回二进制流而不是包络。"""
        task = _call(manager.get_task, device, task_id)

        def read() -> tuple[bytes, str]:
            """读文件，文件不存在转成 40401。"""
            try:
                return device.read_file(task, file_id)
            except KeyError:
                raise ApiError(f"文件不存在：{file_id}", code=40401) from None

        content, media_type = _call_device(device, "读取任务文件", read)
        items = _call(manager.list_files, device, task)
        filename = next(
            (
                str(item["name"]).strip()
                for item in items
                if str(item.get("file_id")) == file_id
                and item.get("name") is not None
                and str(item.get("name")).strip()
            ),
            file_id,
        )
        return Response(
            content=content,
            media_type=media_type,
            headers={"Content-Disposition": _content_disposition(filename)},
        )

    return router


def device_summary(loaded: LoadedDevice) -> dict:
    """把一台加载好的设备整理成设备清单里的一条。

    Args:
        loaded: 加载好的设备。

    Returns:
        含设备标识、类型、名称、入口路径与设备信息的字典。
    """
    device = loaded.device
    instance = loaded.instance
    profile = loaded.profile
    return {
        "device_id": device.device_id,
        "device_type": profile.device_type,
        "vendor": profile.vendor,
        "model": profile.model,
        "name": instance.name,
        "location": instance.location,
        "category": profile.category,
        "description": profile.description,
        "sim": instance.sim,
        "display_order": instance.display_order,
        "status_timeout_seconds": instance.status_timeout_seconds,
        "base_path": f"/devices/{device.device_id}",
        "info": device.get_info(),
    }


def _call(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """执行任务接口的操作，把 TaskError 转成带业务码的接口错误。

    Args:
        fn: 任务管理器的方法。
        args: 位置参数。
        kwargs: 关键字参数。

    Returns:
        方法的返回值。

    Raises:
        ApiError: 任务管理器抛出的业务错误。
    """
    try:
        return fn(*args, **kwargs)
    except TaskError as exc:
        raise ApiError(exc.message, code=exc.code) from exc


def _call_device(device: Device, action: str, fn: Callable[[], Any]) -> Any:
    """执行设备包的调用，把三类异常映射成带业务码的接口错误。

    设备接口不可达按 50001 返回，平台据此把设备标为离线；设备侧异常按 42001；
    其余按未预期错误记日志后 50001。调用方已转换的 ApiError 原样放行。

    Args:
        device: 设备。
        action: 动作说明，用于日志与错误消息。
        fn: 无参的设备包调用。

    Returns:
        调用的返回值。

    Raises:
        ApiError: 调用方已转换的接口错误，或设备包抛出的异常。
    """
    try:
        return fn()
    except ApiError:
        raise
    except DeviceUnreachable as exc:
        raise ApiError(exc.message, code=50001) from exc
    except DeviceError as exc:
        raise ApiError(exc.message, code=42001) from exc
    except Exception:  # noqa: BLE001 - 设备包的异常也要转成标准包络
        logger.exception("设备 %s %s出错", device.device_id, action)
        raise ApiError(f"{action}时设备包出错", code=50001) from None


def _content_disposition(filename: str) -> str:
    """构造下载响应的 Content-Disposition 头。

    先清理文件名里的换行和引号，避免破坏响应头结构；文件名全是 ASCII 时直接
    放进去，含其它字符时按 RFC 5987 追加百分号编码的 filename*，保证中英文文件名均正常。

    Args:
        filename: 文件名。

    Returns:
        Content-Disposition 头的值。
    """
    safe = filename.replace("\r", " ").replace("\n", " ").replace('"', "'")
    if safe.isascii():
        return f'attachment; filename="{safe}"'
    return f"attachment; filename=\"download\"; filename*=UTF-8''{quote(safe)}"


def _device_status(device: Device, manager: TaskManager) -> dict:
    """读取设备状态，并整理成标准 3.1 节的设备状态对象。

    设备接口不可达按 50001 返回，平台据此把设备标为离线；设备侧异常按 42001。

    Args:
        device: 设备。
        manager: 任务管理器，用来判断设备是否有任务在执行。

    Returns:
        设备状态对象。

    Raises:
        ApiError: 读取状态失败。
    """
    status = _call_device(
        device,
        "读取设备状态",
        lambda: dict(device.get_status() or {}),
    )
    current = manager.current_task_id(device.device_id)
    if current is not None:
        status["status"] = "BUSY"
    if status.get("status") not in DEVICE_STATES:
        status["status"] = "IDLE"
    status["device_id"] = device.device_id
    status["current_task_id"] = current
    status.setdefault("error", None)
    status.setdefault("components", [])
    status.setdefault("updated_at", now_text())
    return status

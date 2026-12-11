"""模拟标准接口设备。

按 SLS-PR-01 实现设备侧接口，任务按设定的时长模拟运行。用于开发自测、
后端端到端测试，也可以作为设备厂商实现标准接口时的参考。不随主服务启动。

启动方式：

    cd backend && conda run -n SpecLabOS python -m mock_devices.standard_device --port 8021
"""

import argparse
import threading
import time
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, FastAPI, Header, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

app = FastAPI(title="Mock Standard Device")

DEVICE_ID = "mock-standard-device-01"
DEFAULT_DURATION_SECONDS = 5.0
TERMINAL_STATES = {"COMPLETED", "FAILED", "CANCELED"}

TASK_TYPES: list[dict[str, Any]] = [
    {
        "task_type": "standard_acquire",
        "name": "标准采集",
        "params_schema": {
            "type": "object",
            "properties": {
                "sample_name": {"type": "string", "description": "样品名称"},
                "scans": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 1024,
                    "default": 64,
                    "description": "扫描次数",
                },
                "solvent": {
                    "type": "string",
                    "enum": ["CDCl3", "DMSO", "D2O"],
                    "default": "CDCl3",
                    "description": "溶剂",
                },
            },
            "required": ["sample_name"],
        },
        "result_schema": {"type": "object"},
    },
    {
        "task_type": "standard_clean",
        "name": "清洗",
        "params_schema": {
            "type": "object",
            "properties": {
                "cycles": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 10,
                    "default": 1,
                    "description": "清洗次数",
                },
            },
        },
        "result_schema": {"type": "object"},
    },
]

HTTP_STATUS_BY_CODE: dict[int, int] = {
    40001: 400,
    40101: 401,
    40301: 403,
    40401: 404,
    40901: 409,
    41001: 405,
    41002: 409,
    42001: 422,
    50001: 500,
}

_LOCK = threading.Lock()
_TASKS: dict[str, dict[str, Any]] = {}
_TOKEN = ""


class DeviceError(Exception):
    """按标准包络返回的业务错误。"""

    def __init__(self, code: int, message: str) -> None:
        """初始化业务错误。

        Args:
            code: 标准业务码。
            message: 人类可读的中文描述。
        """
        super().__init__(message)
        self.code = code
        self.message = message


class TaskCreateRequest(BaseModel):
    """创建任务的请求体，字段同 SLS-PR-01 的 POST /tasks。"""

    client_task_id: str | None = None
    task_type: str
    method_id: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    auto_start: bool = False
    priority: int = 0
    callback_url: str | None = None
    remark: str | None = None


def _now_text() -> str:
    """返回当前 UTC 的 ISO 8601 时间。

    Returns:
        当前 UTC 的 ISO 8601 时间文本。
    """
    return datetime.now(timezone.utc).isoformat()


def _ok(data: Any) -> dict:
    """包一层成功包络。

    Args:
        data: 放在包络 data 里的数据。

    Returns:
        标准成功包络。
    """
    return {"code": 0, "message": "ok", "data": data, "timestamp": _now_text()}


@app.exception_handler(DeviceError)
async def _handle_device_error(request, exc: DeviceError) -> JSONResponse:
    """把业务错误写成标准的错误包络。

    Args:
        request: 触发错误的请求。
        exc: 设备侧抛出的业务错误。

    Returns:
        按业务码选择 HTTP 状态码的错误响应。
    """
    return JSONResponse(
        status_code=HTTP_STATUS_BY_CODE.get(exc.code, 400),
        content={
            "code": exc.code,
            "message": exc.message,
            "data": None,
            "timestamp": _now_text(),
        },
    )


@app.exception_handler(RequestValidationError)
async def _handle_validation_error(request, exc: RequestValidationError) -> JSONResponse:
    """把请求体校验失败写成标准的错误包络。

    Args:
        request: 触发错误的请求。
        exc: 请求体校验错误。

    Returns:
        业务码为 40001 的错误响应。
    """
    first = exc.errors()[0] if exc.errors() else {}
    field = ".".join(str(part) for part in first.get("loc", [])[1:]) or "请求体"
    return JSONResponse(
        status_code=400,
        content={
            "code": 40001,
            "message": f"参数校验失败：{field} {first.get('msg', '不合法')}",
            "data": None,
            "timestamp": _now_text(),
        },
    )


def reset_for_test() -> None:
    """清空全部任务并取消令牌，测试用。"""
    global _TOKEN
    with _LOCK:
        _TASKS.clear()
    _TOKEN = ""


def set_token(token: str) -> None:
    """设置访问令牌；为空串时不校验。

    Args:
        token: 令牌。
    """
    global _TOKEN
    _TOKEN = token


def _authorize(
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None),
) -> None:
    """校验令牌；没有设置令牌时放行。

    Args:
        authorization: Authorization 请求头。
        x_api_key: X-API-Key 请求头。

    Raises:
        DeviceError: 令牌缺失或不匹配。
    """
    if not _TOKEN:
        return
    if authorization == f"Bearer {_TOKEN}" or x_api_key == _TOKEN:
        return
    raise DeviceError(40101, "认证失败：Token 缺失、无效或已过期")


router = APIRouter(prefix="/api/v1", dependencies=[Depends(_authorize)])


def _public(task: dict[str, Any]) -> dict[str, Any]:
    """去掉以下划线开头的内部字段。

    Args:
        task: 内部任务对象。

    Returns:
        可以返回给调用方的任务对象。
    """
    return {key: value for key, value in task.items() if not key.startswith("_")}


def _get_locked(task_id: str) -> dict[str, Any]:
    """在持锁时取任务；需要调用方已经持有 _LOCK。

    Args:
        task_id: 任务 ID。

    Returns:
        任务对象。

    Raises:
        DeviceError: 任务不存在。
    """
    task = _TASKS.get(task_id)
    if task is None:
        raise DeviceError(40401, f"任务不存在：{task_id}")
    return task


def _start_locked(task: dict[str, Any]) -> None:
    """在持锁时把任务从已创建切到运行中。"""
    task["status"] = "RUNNING"
    task["started_at"] = _now_text()
    task["_started_at"] = time.monotonic()
    task["step"] = "模拟执行"


def _advance_locked(task: dict[str, Any]) -> None:
    """在持锁时按经过的时间推进任务状态。"""
    if task["status"] != "RUNNING":
        return
    elapsed = time.monotonic() - task["_started_at"]
    duration = task["_duration"]
    if task["_sim_fail"] and elapsed >= duration * 0.6:
        task["status"] = "FAILED"
        task["progress"] = 60
        task["ended_at"] = _now_text()
        task["step"] = ""
        task["error"] = {
            "code": "E-SIM-01",
            "message": "模拟失败：由任务参数 sim_fail 触发",
        }
        return
    task["progress"] = min(99, int(elapsed / duration * 100)) if duration > 0 else 99
    if elapsed >= duration:
        task["status"] = "COMPLETED"
        task["progress"] = 100
        task["ended_at"] = _now_text()
        task["result_ready"] = True
        task["step"] = ""


def _refresh(task_id: str) -> dict[str, Any]:
    """推进并返回任务的对外视图。

    Args:
        task_id: 任务 ID。

    Returns:
        不含内部字段的任务对象。
    """
    with _LOCK:
        task = _get_locked(task_id)
        _advance_locked(task)
        return _public(task)


def _validate_params(definition: dict[str, Any], params: dict[str, Any]) -> None:
    """按任务类型校验必填项与枚举取值。

    Args:
        definition: 任务类型定义。
        params: 任务参数。

    Raises:
        DeviceError: 必填参数缺失或取值不在枚举里。
    """
    schema = definition.get("params_schema") or {}
    for name in schema.get("required") or []:
        if params.get(name) in (None, ""):
            raise DeviceError(40001, f"参数校验失败：缺少必填参数 {name}")
    for name, prop in (schema.get("properties") or {}).items():
        choices = prop.get("enum")
        if choices and name in params and params[name] not in choices:
            raise DeviceError(
                40001,
                f"参数校验失败：{name} 只能取 {'、'.join(map(str, choices))}",
            )


@router.get("/device/info")
def device_info() -> dict:
    """返回设备信息与能力声明。

    Returns:
        含设备信息、支持的动作与任务类型清单的成功包络。
    """
    return _ok(
        {
            "device_id": DEVICE_ID,
            "vendor": "示例仪器",
            "model": "MockStandard",
            "serial_number": "SN-MOCK-001",
            "firmware_version": "1.0.0",
            "api_version": "1.0",
            "capabilities": [
                "task.create",
                "task.stop",
                "task.start",
                "task.pause",
                "task.resume",
                "task.list",
            ],
            "task_types": TASK_TYPES,
            "support_callback": False,
            "support_queue": False,
            "description": "模拟标准接口设备，只用于开发与测试",
        }
    )


@router.get("/device/status")
def device_status() -> dict:
    """返回设备实时状态；有任务在运行时为 BUSY。

    Returns:
        含设备状态的成功包络。
    """
    with _LOCK:
        busy = any(task["status"] == "RUNNING" for task in _TASKS.values())
    return _ok(
        {
            "device_id": DEVICE_ID,
            "status": "BUSY" if busy else "IDLE",
            "current_task_id": None,
            "error": None,
            "components": [],
            "updated_at": _now_text(),
        }
    )


@router.post("/tasks")
def create_task(payload: TaskCreateRequest) -> dict:
    """创建任务；同一 client_task_id 重复提交返回已有任务。

    Args:
        payload: 创建任务的请求体。

    Returns:
        新建任务或已有任务的成功包络。
    """
    definition = next(
        (item for item in TASK_TYPES if item["task_type"] == payload.task_type),
        None,
    )
    if definition is None:
        raise DeviceError(40001, f"参数校验失败：不支持的任务类型 {payload.task_type}")
    _validate_params(definition, payload.params)
    try:
        duration = max(
            float(payload.params.get("sim_duration_seconds", DEFAULT_DURATION_SECONDS)),
            0.0,
        )
    except (TypeError, ValueError) as exc:
        raise DeviceError(
            40001, "参数校验失败：sim_duration_seconds 必须是数字"
        ) from exc
    with _LOCK:
        if payload.client_task_id:
            for existing in _TASKS.values():
                if existing["client_task_id"] == payload.client_task_id:
                    return _ok(_public(existing))
        task_id = f"T-{uuid4().hex[:12].upper()}"
        task: dict[str, Any] = {
            "task_id": task_id,
            "client_task_id": payload.client_task_id,
            "task_type": payload.task_type,
            "status": "CREATED",
            "progress": 0,
            "step": "",
            "eta": None,
            "params": {
                key: value
                for key, value in payload.params.items()
                if not key.startswith("sim_")
            },
            "error": None,
            "created_at": _now_text(),
            "started_at": None,
            "ended_at": None,
            "result_ready": False,
            "_duration": duration,
            "_sim_fail": bool(payload.params.get("sim_fail", False)),
            "_started_at": 0.0,
        }
        _TASKS[task_id] = task
        if payload.auto_start:
            _start_locked(task)
        return _ok(_public(task))


@router.get("/tasks")
def list_tasks() -> dict:
    """按创建时间倒序返回任务列表。

    Returns:
        含任务列表与分页信息的成功包络。
    """
    with _LOCK:
        items = [_public(task) for task in _TASKS.values()]
    items.sort(key=lambda item: item["created_at"], reverse=True)
    return _ok({"items": items, "page": 1, "page_size": 100, "total": len(items)})


@router.get("/tasks/{task_id}")
def get_task(task_id: str) -> dict:
    """返回任务详情。

    Args:
        task_id: 任务 ID。

    Returns:
        推进到当前时刻的任务详情。
    """
    return _ok(_refresh(task_id))


@router.post("/tasks/{task_id}/start")
def start_task(task_id: str) -> dict:
    """启动已创建的任务；重复启动返回当前状态。

    Args:
        task_id: 任务 ID。

    Returns:
        启动后的任务详情。
    """
    with _LOCK:
        task = _get_locked(task_id)
        if task["status"] == "RUNNING":
            return _ok(_public(task))
        if task["status"] != "CREATED":
            raise DeviceError(40901, f"状态冲突：任务当前是 {task['status']}，不能启动")
        _start_locked(task)
        return _ok(_public(task))


@router.post("/tasks/{task_id}/pause")
def pause_task(task_id: str) -> dict:
    """暂停运行中的任务，记下剩余时长。

    Args:
        task_id: 任务 ID。

    Returns:
        暂停后的任务详情。
    """
    with _LOCK:
        task = _get_locked(task_id)
        if task["status"] == "PAUSED":
            return _ok(_public(task))
        if task["status"] != "RUNNING":
            raise DeviceError(40901, f"状态冲突：任务当前是 {task['status']}，不能暂停")
        _advance_locked(task)
        if task["status"] != "RUNNING":
            return _ok(_public(task))
        task["_remaining"] = max(
            task["_duration"] - (time.monotonic() - task["_started_at"]),
            0.0,
        )
        task["status"] = "PAUSED"
        return _ok(_public(task))


@router.post("/tasks/{task_id}/resume")
def resume_task(task_id: str) -> dict:
    """恢复已暂停的任务；运行中的任务直接返回。

    Args:
        task_id: 任务 ID。

    Returns:
        恢复后的任务详情。
    """
    with _LOCK:
        task = _get_locked(task_id)
        if task["status"] == "RUNNING":
            return _ok(_public(task))
        if task["status"] != "PAUSED":
            raise DeviceError(40901, f"状态冲突：任务当前是 {task['status']}，不能继续")
        task["_duration"] = task.pop("_remaining", task["_duration"])
        _start_locked(task)
        return _ok(_public(task))


@router.post("/tasks/{task_id}/stop")
def stop_task(task_id: str) -> dict:
    """停止任务；已结束的任务再停止返回状态冲突。

    Args:
        task_id: 任务 ID。

    Returns:
        已取消的任务详情。
    """
    with _LOCK:
        task = _get_locked(task_id)
        if task["status"] in TERMINAL_STATES:
            raise DeviceError(40901, f"状态冲突：任务已是终态 {task['status']}，不能停止")
        task["status"] = "CANCELED"
        task["ended_at"] = _now_text()
        task["step"] = ""
        return _ok(_public(task))


@router.get("/tasks/{task_id}/results")
def get_results(task_id: str) -> dict:
    """返回任务结果；未就绪时返回 40901，失败或取消的任务返回空结果。

    Args:
        task_id: 任务 ID。

    Returns:
        含指标与数据的任务结果成功包络。
    """
    task = _refresh(task_id)
    if task["status"] in ("FAILED", "CANCELED"):
        return _ok({"task_id": task_id, "status": task["status"], "metrics": [], "data": {}})
    if task["status"] != "COMPLETED" or not task["result_ready"]:
        raise DeviceError(40901, "状态冲突：任务结果尚未就绪")
    return _ok(
        {
            "task_id": task_id,
            "status": task["status"],
            "metrics": [
                {
                    "key": "scans",
                    "name": "扫描次数",
                    "value": task["params"].get("scans", 64),
                    "unit": "次",
                }
            ],
            "data": {"task_type": task["task_type"], "params": task["params"], "mock": True},
            "file_ids": ["F-0001"],
        }
    )


@router.get("/tasks/{task_id}/files")
def list_files(task_id: str) -> dict:
    """返回任务的结果文件清单。

    Args:
        task_id: 任务 ID。

    Returns:
        含文件列表与分页信息的成功包络。
    """
    task = _refresh(task_id)
    if task["status"] != "COMPLETED":
        raise DeviceError(40901, "状态冲突：任务没有产生结果文件")
    return _ok(
        {
            "items": [
                {
                    "file_id": "F-0001",
                    "name": f"{task_id}-result.csv",
                    "format": "csv",
                    "size": 32,
                    "category": "report",
                    "checksum": None,
                    "created_at": task["ended_at"],
                }
            ],
            "page": 1,
            "page_size": 20,
            "total": 1,
        }
    )


@router.get("/tasks/{task_id}/files/{file_id}/download")
def download_file(task_id: str, file_id: str) -> Response:
    """下载结果文件，返回文本内容而不是 JSON 包络。

    Args:
        task_id: 任务 ID。
        file_id: 文件 ID。

    Returns:
        CSV 文件响应。
    """
    task = _refresh(task_id)
    if file_id != "F-0001" or task["status"] != "COMPLETED":
        raise DeviceError(40401, f"文件不存在：{file_id}")
    content = f"task,{task_id}\nstatus,COMPLETED\n"
    return Response(
        content=content,
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="{task_id}-result.csv"',
            "Content-Length": str(len(content.encode("utf-8"))),
        },
    )


# 路由必须先全部登记到 router 上，再挂到应用：include_router 只复制调用当时已有的路由
app.include_router(router)


def main() -> None:
    """解析参数并启动模拟设备。"""
    parser = argparse.ArgumentParser(description="模拟 SLS-PR-01 标准接口设备")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址")
    parser.add_argument("--port", type=int, default=8021, help="监听端口")
    parser.add_argument("--token", default="", help="访问令牌，为空时不校验")
    args = parser.parse_args()
    set_token(args.token)

    import uvicorn

    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()

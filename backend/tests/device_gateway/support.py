"""内置设备网关测试辅助：写配置、复制模板包、装配测试路由应用、起假的厂商 HTTP 服务。"""

import json
import shutil
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import yaml
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.device_gateway.config import load_config
from app.device_gateway.envelope import HTTP_STATUS_BY_CODE, ApiError, error_body, ok
from app.device_gateway.loader import DEFAULT_DEVICES_DIR, build_devices
from app.device_gateway.routes import device_router, device_summary
from app.device_gateway.store import TaskStore
from app.device_gateway.tasks import TaskManager

DEVICES_DIR = DEFAULT_DEVICES_DIR
TEMPLATE_DIR = DEVICES_DIR / "_template"


def write_config(
    path: Path,
    devices: dict | None = None,
    *,
    store_path: str = ":memory:",
) -> Path:
    """写一份内置设备网关配置文件。

    Args:
        path: 配置文件路径。
        devices: devices 一节的内容。
        store_path: 任务账本路径，默认用内存库。

    Returns:
        配置文件路径。
    """
    content = {
        "store": {"path": store_path, "retention_days": 7},
        "devices": devices or {},
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(content, allow_unicode=True), encoding="utf-8")
    return path


def prepare_demo_package(tmp_path: Path) -> Path:
    """把设备包模板复制成 tmp_path/devices/demo。

    Args:
        tmp_path: 临时目录。

    Returns:
        设备包根目录。
    """
    devices_dir = tmp_path / "devices"
    shutil.copytree(TEMPLATE_DIR, devices_dir / "demo", dirs_exist_ok=True)
    return devices_dir


def build_app(
    tmp_path: Path,
    devices: dict | None = None,
    *,
    devices_dir: Path | None = None,
    store_path: str = ":memory:",
) -> FastAPI:
    """用临时配置装配一个仅挂载标准设备路由的测试 FastAPI 应用。

    Args:
        tmp_path: 临时目录。
        devices: devices 一节的内容；为 None 时装一台来自模板包的设备 demo-01。
        devices_dir: 设备包根目录；为 None 时用临时目录里复制的模板包。
        store_path: 任务账本路径。

    Returns:
        FastAPI 测试应用，state 上带 config、store、manager、loaded_devices。
    """
    if devices is None:
        devices = {"demo-01": {"package": "demo"}}
    if devices_dir is None:
        devices_dir = prepare_demo_package(tmp_path)
    config_file = write_config(
        tmp_path / "gateway.yaml",
        devices,
        store_path=store_path,
    )
    config = load_config(config_file)
    if config.store.path != ":memory:":
        Path(config.store.path).resolve().parent.mkdir(parents=True, exist_ok=True)
    store = TaskStore(config.store.path)
    manager = TaskManager(store)
    manager.recover_after_restart()
    loaded = build_devices(config, devices_dir)

    async def allow() -> None:
        """测试路由不额外校验网关令牌。"""

    application = FastAPI(title="SpecLabOS Device Gateway Test")

    @application.exception_handler(ApiError)
    def _api_error_handler(_request: Request, exc: ApiError) -> JSONResponse:
        status_code = HTTP_STATUS_BY_CODE.get(exc.code, 400)
        return JSONResponse(status_code=status_code, content=error_body(exc.code, exc.message))

    @application.exception_handler(RequestValidationError)
    def _validation_error_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        location = ".".join(str(part) for part in first.get("loc", ())) or "请求体"
        message = f"参数校验失败：{location} {first.get('msg', '不合法')}"
        return JSONResponse(status_code=400, content=error_body(40001, message))

    for item in loaded:
        application.include_router(device_router(item.device, manager, allow))

    @application.get("/api/v1/devices")
    def list_devices() -> dict:
        return ok({"items": [device_summary(item) for item in loaded]})

    application.state.config = config
    application.state.store = store
    application.state.manager = manager
    application.state.loaded_devices = loaded
    return application


class FakeVendorServer:
    """用标准库起的假厂商 HTTP 服务，按（方法，路径）返回预设响应。"""

    def __init__(self) -> None:
        """初始化为空的路由表与请求记录。"""
        self.routes: dict[tuple[str, str], dict] = {}
        self.requests: list[dict] = []
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        """服务地址，形如 http://127.0.0.1:端口。"""
        assert self._server is not None, "假厂商服务还没启动"
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    @property
    def port(self) -> int:
        """监听端口。"""
        assert self._server is not None, "假厂商服务还没启动"
        return int(self._server.server_address[1])

    def start(self) -> str:
        """在回环地址的空闲端口上启动服务。

        Returns:
            服务地址。
        """
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _VendorHandler)
        self._server.gateway_fake = self
        self._thread = threading.Thread(
            target=self._server.serve_forever, name="fake-vendor", daemon=True
        )
        self._thread.start()
        return self.base_url

    def stop(self) -> None:
        """关掉服务。"""
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None


class _VendorHandler(BaseHTTPRequestHandler):
    """假厂商服务的请求处理：查路由表，并记下每个请求。"""

    def do_GET(self) -> None:
        """处理 GET 请求。"""
        self._handle()

    def do_POST(self) -> None:
        """处理 POST 请求。"""
        self._handle()

    def log_message(self, format: str, *args) -> None:
        """不往测试输出里打访问日志。"""

    def _handle(self) -> None:
        """按路由表回应，没登记的路径返回 404。"""
        fake: FakeVendorServer = self.server.gateway_fake
        parsed = urlsplit(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            body = json.loads(raw) if raw else None
        except ValueError:
            body = None
        fake.requests.append(
            {
                "method": self.command,
                "path": parsed.path,
                "query": parse_qs(parsed.query),
                "json": body,
            }
        )
        route = fake.routes.get((self.command, parsed.path))
        if route is None:
            self._respond(404, json_body={"code": 404, "msg": f"没有这个接口：{self.path}"})
            return
        if route.get("delay"):
            time.sleep(route["delay"])
        self._respond(
            route.get("status", 200),
            json_body=route.get("json"),
            text=route.get("text"),
        )

    def _respond(self, status: int, json_body: dict | None = None, text: str | None = None) -> None:
        """写回响应。

        Args:
            status: HTTP 状态码。
            json_body: JSON 响应体。
            text: 文本响应体，优先于 json_body。
        """
        if text is not None:
            payload = text.encode("utf-8")
            media_type = "text/plain"
        else:
            payload = json.dumps(json_body or {}, ensure_ascii=False).encode("utf-8")
            media_type = "application/json"
        self.send_response(status)
        self.send_header("Content-Type", media_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

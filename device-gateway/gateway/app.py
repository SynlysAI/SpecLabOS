"""应用装配：加载配置与设备包，挂路由，处理鉴权与错误。"""

import hmac
import logging
import os
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from threading import Event, Thread

from fastapi import Depends, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from gateway.config import AuthConfig, ConfigError, load_config
from gateway.envelope import HTTP_STATUS_BY_CODE, ApiError, error_body, ok
from gateway.loader import DEFAULT_DEVICES_DIR, build_devices
from gateway.routes import device_router, device_summary
from gateway.store import TaskStore
from gateway.tasks import TaskManager

logger = logging.getLogger(__name__)

GATEWAY_VERSION = "0.1.0"
RETENTION_CHECK_SECONDS = 86400.0


class RetentionRunner:
    """每天清理一次到期的已结束任务。"""

    def __init__(self, manager: TaskManager, retention_days: int) -> None:
        """初始化清理线程。

        Args:
            manager: 任务管理器。
            retention_days: 已结束任务的保留天数。
        """
        self._manager = manager
        self._retention_days = retention_days
        self._stop_event = Event()
        self._thread: Thread | None = None

    @property
    def is_running(self) -> bool:
        """线程是否在运行。"""
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        """启动后台清理线程。"""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = Thread(target=self._loop, name="task-retention", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """停止后台清理线程。"""
        self._stop_event.set()
        thread = self._thread
        self._thread = None
        if thread is not None and thread.is_alive():
            thread.join(timeout=2)

    def _loop(self) -> None:
        """按固定周期清理到期任务。"""
        while not self._stop_event.wait(RETENTION_CHECK_SECONDS):
            try:
                removed = self._manager.cleanup(self._retention_days)
            except Exception:  # noqa: BLE001 - 清理失败留到下一轮
                logger.exception("清理到期任务失败")
            else:
                logger.info("清理了 %s 条到期任务", removed)


def build_auth_dependency(config: AuthConfig) -> Callable:
    """按配置构造鉴权依赖。

    auth.token_env 留空时不校验，仅限开发环境；配置了变量名但环境变量没有设置时
    拒绝启动，避免鉴权静默关闭。

    Args:
        config: 鉴权配置。

    Returns:
        FastAPI 的依赖函数。

    Raises:
        ConfigError: 已配置 token_env，但对应环境变量未设置或为空。
    """
    token_env = (config.token_env or "").strip()
    if not token_env:

        async def allow() -> None:
            """未配置令牌变量名，不校验。"""

        return allow

    token = os.environ.get(token_env, "").strip()
    if not token:
        raise ConfigError(
            f"已配置 auth.token_env={token_env}，但环境变量没有设置；"
            "开发环境请把 auth.token_env 留空"
        )
    expected_token = token.encode("utf-8")
    expected_bearer = f"Bearer {token}".encode("utf-8")

    async def require_token(
        authorization: str | None = Header(default=None),
        x_api_key: str | None = Header(default=None),
    ) -> None:
        """校验 Bearer 令牌或 API Key。

        Args:
            authorization: Authorization 请求头。
            x_api_key: X-API-Key 请求头。

        Raises:
            ApiError: 令牌缺失或不匹配（40101）。
        """
        if (
            authorization is not None
            and hmac.compare_digest(authorization.encode("utf-8"), expected_bearer)
        ) or (
            x_api_key is not None
            and hmac.compare_digest(x_api_key.encode("utf-8"), expected_token)
        ):
            return
        raise ApiError("认证失败：Token 缺失、无效或已过期", code=40101)

    return require_token


def create_app(
    config_path: str | Path | None = None,
    *,
    devices_dir: Path | None = None,
    start_background: bool = True,
) -> FastAPI:
    """装配网关应用。

    Args:
        config_path: 配置文件路径；为 None 时按 load_config 的默认规则找。
        devices_dir: 设备包根目录；为 None 时用仓库里的 devices/。
        start_background: 是否启动到期清理线程，测试里关掉。

    Returns:
        FastAPI 应用，state 上带 config、store、manager、loaded_devices。
    """
    config = load_config(config_path)
    require_token = build_auth_dependency(config.auth)
    store = _open_store(config.store.path)
    manager = TaskManager(store)
    loaded = build_devices(config, devices_dir or DEFAULT_DEVICES_DIR)
    recovered = manager.recover_after_restart()
    if recovered:
        logger.warning("上次运行遗留的 %s 个未结束任务已标为失败", recovered)
    manager.cleanup(config.store.retention_days)
    retention = RetentionRunner(manager, config.store.retention_days)
    if start_background:
        retention.start()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        """关闭时停掉清理线程与在跑的任务，并关账本。"""
        yield
        retention.stop()
        manager.shutdown()
        store.close()

    application = FastAPI(
        title="SpecLabOS Device Gateway",
        version=GATEWAY_VERSION,
        lifespan=lifespan,
    )
    application.add_exception_handler(ApiError, _api_error_handler)
    application.add_exception_handler(RequestValidationError, _validation_error_handler)
    application.add_exception_handler(Exception, _unexpected_error_handler)
    for item in loaded:
        application.include_router(device_router(item.device, manager, require_token))

    @application.get("/api/v1/health")
    def health() -> dict:
        """存活检查，不需要鉴权，只返回状态与网关版本。"""
        return ok({"status": "ok", "version": GATEWAY_VERSION})

    @application.get("/api/v1/devices", dependencies=[Depends(require_token)])
    def list_devices() -> dict:
        """返回托管的设备清单，供平台发现设备。"""
        items = []
        for item in loaded:
            try:
                items.append(device_summary(item))
            except Exception:  # noqa: BLE001 - 单台设备出错不影响其余设备被发现
                logger.exception(
                    "读取设备 %s 清单条目失败，已跳过", item.device.device_id
                )
        return ok({"items": items})

    application.state.config = config
    application.state.store = store
    application.state.manager = manager
    application.state.loaded_devices = loaded
    return application


def _open_store(store_path: str) -> TaskStore:
    """打开任务账本，文件路径的上级目录不存在时先建出来。

    Args:
        store_path: SQLite 文件路径，":memory:" 表示只用内存。

    Returns:
        任务账本。
    """
    if store_path != ":memory:":
        Path(store_path).resolve().parent.mkdir(parents=True, exist_ok=True)
    return TaskStore(store_path)


def _api_error_handler(_request: Request, exc: ApiError) -> JSONResponse:
    """把业务错误转成带 HTTP 状态码的标准包络。"""
    status_code = HTTP_STATUS_BY_CODE.get(exc.code, 400)
    return JSONResponse(status_code=status_code, content=error_body(exc.code, exc.message))


def _validation_error_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
    """请求参数不合法时按标准返回 40001，而不是框架默认的 422。"""
    first = exc.errors()[0] if exc.errors() else {}
    location = ".".join(str(part) for part in first.get("loc", ())) or "请求体"
    message = f"参数校验失败：{location} {first.get('msg', '不合法')}"
    return JSONResponse(status_code=400, content=error_body(40001, message))


def _unexpected_error_handler(_request: Request, _exc: Exception) -> JSONResponse:
    """兜底处理未预期异常，保证任何接口出错都返回统一包络。"""
    logger.exception("网关处理请求时发生未预期错误")
    return JSONResponse(status_code=500, content=error_body(50001, "网关内部错误"))

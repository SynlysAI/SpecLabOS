"""AGV 转运超时扫描器。"""

from __future__ import annotations

import logging
from collections.abc import Callable
from threading import Event, Thread

from pymongo.errors import ConnectionFailure, ServerSelectionTimeoutError

from app.agv.service import AgvTransportService
from app.core.mongo import reset_mongo_client

logger = logging.getLogger(__name__)

# 扫描周期（秒）
SWEEP_INTERVAL_SECONDS = 15


class AgvTransportSweeper:
    """周期扫描未结束的 AGV 转运，把到期的任务向调度系统请求删除。

    状态推进委托给 AgvTransportService.sweep_timeouts，回调与扫描共用同一套状态机。
    """

    def __init__(self, service_factory: Callable[[], AgvTransportService]) -> None:
        """初始化扫描器。

        Args:
            service_factory: 返回 AGV 转运服务的函数；真正开始扫描时才调用，
                应用关闭时即使从没启动过扫描也不会去连数据库。
        """
        self._service_factory = service_factory
        self._stop_event = Event()
        self._thread: Thread | None = None

    def start(self) -> None:
        """启动后台扫描线程。"""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = Thread(
            target=self._sweep_loop,
            name="agv-transport-sweeper",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        """停止后台扫描线程。"""
        self._stop_event.set()
        thread = self._thread
        self._thread = None
        if thread is not None and thread.is_alive():
            thread.join(timeout=2)

    def _sweep_loop(self) -> None:
        """按固定周期扫描超时的转运。"""
        while not self._stop_event.is_set():
            try:
                self._service_factory().sweep_timeouts()
            except (ServerSelectionTimeoutError, ConnectionFailure):
                reset_mongo_client()
                logger.warning(
                    "MongoDB 连接异常，已重置客户端缓存，%ds 后重试",
                    SWEEP_INTERVAL_SECONDS,
                )
            except Exception:  # noqa: BLE001
                logger.exception(
                    "AGV 转运超时扫描异常，%ds 后重试",
                    SWEEP_INTERVAL_SECONDS,
                )
            self._stop_event.wait(SWEEP_INTERVAL_SECONDS)

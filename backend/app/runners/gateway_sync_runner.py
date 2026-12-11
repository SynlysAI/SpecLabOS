"""设备网关同步线程：启动后立刻同步一次，之后按固定间隔同步。"""

import logging
from threading import Event, Thread

from app.core.config import get_settings
from app.services.gateway_sync_service import GatewaySyncService

logger = logging.getLogger(__name__)

MIN_SYNC_INTERVAL_SECONDS = 5


class GatewaySyncRunner:
    """周期调用同步服务。同步失败只记日志，由下一轮重试。"""

    def __init__(self, service: GatewaySyncService) -> None:
        """初始化同步线程。

        Args:
            service: 设备网关同步服务。
        """
        self._service = service
        self._stop_event = Event()
        self._thread: Thread | None = None

    def start(self) -> None:
        """启动后台同步线程。"""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = Thread(
            target=self._loop,
            name="gateway-sync",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        """停止后台同步线程。"""
        self._stop_event.set()
        thread = self._thread
        self._thread = None
        if thread is not None and thread.is_alive():
            thread.join(timeout=2)

    def _loop(self) -> None:
        """启动后立刻同步一次，之后按固定间隔同步。"""
        interval = max(
            get_settings().gateway.sync_interval_seconds,
            MIN_SYNC_INTERVAL_SECONDS,
        )
        while not self._stop_event.is_set():
            try:
                self._service.sync()
            except Exception:  # noqa: BLE001 - 同步出错不能让线程退出
                logger.exception("设备网关同步异常")
            self._stop_event.wait(interval)

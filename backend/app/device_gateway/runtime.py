"""内置设备网关运行时：加载设备包、注册到平台、管理任务账本与优雅关闭。"""

import logging
import os
import threading
from pathlib import Path
from threading import Event, Thread

from app.adapters.standard_api_config import unregister_standard_device
from app.adapters.standard_capabilities import standard_capability_keys
from app.adapters.standard_onboarding import onboard_standard_device
from app.core.config import DeviceItemSettings, get_settings
from app.device_gateway.config import ConfigError, GatewayConfig, load_optional_config
from app.device_gateway.loader import DEFAULT_DEVICES_DIR, LoadedDevice, build_devices
from app.device_gateway.local_client import (
    register_inprocess_device,
    unregister_inprocess_device,
)
from app.device_gateway.store import TaskStore
from app.device_gateway.tasks import TaskManager
from app.devices.registry import (
    get_device,
    list_devices,
    unregister_capability,
    unregister_device,
)
from app.services.device_catalog_service import invalidate_device_info_cache

logger = logging.getLogger(__name__)

RETENTION_CHECK_SECONDS = 86400.0
AUTO_LOAD_ENV = "DEVICE_GATEWAY_AUTO_LOAD"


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
        self._thread = Thread(target=self._loop, name="gateway-task-retention", daemon=True)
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
                logger.exception("清理设备网关到期任务失败")
            else:
                logger.info("清理了 %s 条设备网关到期任务", removed)


class EmbeddedDeviceGateway:
    """嵌入 SpecLabOS 后端的设备网关运行时。

    启动时按 config/gateway.yaml 扫描并实例化设备包，直接注册成平台标准设备，
    由进程内客户端直连调用，不再需要独立进程或远程发现同步。
    """

    def __init__(self) -> None:
        """初始化空运行态。"""
        self._lock = threading.RLock()
        self._loaded = False
        self._config: GatewayConfig | None = None
        self._store: TaskStore | None = None
        self._manager: TaskManager | None = None
        self._retention: RetentionRunner | None = None
        self._loaded_devices: list[LoadedDevice] = []
        self._registered_vendors: dict[str, str] = {}

    @property
    def is_loaded(self) -> bool:
        """是否已加载配置与设备。"""
        return self._loaded

    @property
    def manager(self) -> TaskManager | None:
        """当前任务管理器；未加载时为 None。"""
        return self._manager

    @property
    def loaded_devices(self) -> list[LoadedDevice]:
        """当前已加载的设备实例列表副本。"""
        with self._lock:
            return list(self._loaded_devices)

    @staticmethod
    def _open_store(store_path: str) -> TaskStore:
        """打开 SQLite 任务账本，父目录不存在时先创建。

        Args:
            store_path: SQLite 文件路径，":memory:" 表示内存库。

        Returns:
            打开的 TaskStore。
        """
        if store_path != ":memory:":
            Path(store_path).resolve().parent.mkdir(parents=True, exist_ok=True)
        return TaskStore(store_path)

    @staticmethod
    def _cleanup_unused_capabilities(vendor: str) -> None:
        """回收已没有任何设备使用的厂商标准能力键。

        Args:
            vendor: 厂商标识。
        """
        vendor = vendor.strip()
        if not vendor:
            return
        keys = set(standard_capability_keys(vendor))
        in_use = any(
            keys.intersection(device.capabilities) for device in list_devices()
        )
        if not in_use:
            for key in keys:
                unregister_capability(key)

    def ensure_loaded(
        self,
        config_path: str | Path | None = None,
        *,
        devices_dir: Path | None = None,
        start_background: bool = False,
    ) -> list[LoadedDevice]:
        """幂等加载设备网关；已加载时直接返回当前设备列表。

        Args:
            config_path: 可选配置文件路径；为 None 时按默认路径加载。
            devices_dir: 可选设备包目录；为 None 时用内置 devices/。
            start_background: 是否启动后台到期清理线程。

        Returns:
            已加载的设备列表。
        """
        with self._lock:
            if self._loaded:
                if start_background and self._retention is not None:
                    self._retention.start()
                return list(self._loaded_devices)
            if config_path is None and os.environ.get(AUTO_LOAD_ENV, "1").strip() == "0":
                return []
            return self.load(
                config_path,
                devices_dir=devices_dir,
                start_background=start_background,
            )

    def load(
        self,
        config_path: str | Path | None = None,
        *,
        devices_dir: Path | None = None,
        start_background: bool = False,
    ) -> list[LoadedDevice]:
        """加载设备网关配置并把启用的设备注册到平台。

        Args:
            config_path: 配置文件路径；为 None 时读 config/gateway.yaml，不存在时跳过。
            devices_dir: 设备包根目录。
            start_background: 是否启动每日到期清理线程。

        Returns:
            加载好的设备列表。

        Raises:
            ConfigError: 配置文件存在但内容不合法。
        """
        with self._lock:
            if self._loaded:
                self.shutdown()
            config = load_optional_config(config_path)
            if config is None:
                logger.info(
                    "未找到 config/gateway.yaml，跳过内置设备网关加载（可从 config/gateway.example.yaml 复制）"
                )
                self._loaded = True
                return []
            store = self._open_store(config.store.path)
            manager = TaskManager(store)
            recovered = manager.recover_after_restart()
            if recovered:
                logger.warning("上次运行遗留的 %s 个未结束设备任务已标为失败", recovered)
            manager.cleanup(config.store.retention_days)
            loaded = build_devices(config, devices_dir or DEFAULT_DEVICES_DIR)
            retention = RetentionRunner(manager, config.store.retention_days)

            self._config = config
            self._store = store
            self._manager = manager
            self._retention = retention
            self._loaded_devices = loaded
            self._registered_vendors = {}

            for item in loaded:
                self._register_device(item, manager)

            if start_background:
                retention.start()
            self._loaded = True
            logger.info(
                "内置设备网关已加载 %s 台设备：%s",
                len(loaded),
                ", ".join(item.device.device_id for item in loaded) or "（无）",
            )
            return list(loaded)

    def start_background(self) -> None:
        """确保网关已加载并启动到期清理线程。"""
        try:
            self.ensure_loaded(start_background=True)
        except ConfigError:
            logger.exception("内置设备网关配置有误，启动阶段未加载设备")
            raise

    def shutdown(self, wait_seconds: float = 5.0) -> None:
        """优雅关闭内置设备网关：停清理线程、停在跑任务、关账本并注销设备。

        Args:
            wait_seconds: 等待在跑任务结束的最长秒数。
        """
        with self._lock:
            if self._retention is not None:
                self._retention.stop()
                self._retention = None
            if self._manager is not None:
                self._manager.shutdown(wait_seconds=wait_seconds)
                self._manager = None
            if self._store is not None:
                self._store.close()
                self._store = None
            for device_id, vendor in list(self._registered_vendors.items()):
                self._unregister_device(device_id, vendor)
            self._registered_vendors.clear()
            self._loaded_devices = []
            self._config = None
            self._loaded = False

    def _register_device(self, loaded: LoadedDevice, manager: TaskManager) -> None:
        """把一台加载好的设备注册到平台注册表与进程内客户端表。

        Args:
            loaded: 加载好的设备实例。
            manager: 任务管理器。
        """
        device = loaded.device
        instance = loaded.instance
        profile = loaded.profile
        device_id = device.device_id
        if get_device(device_id) is not None:
            logger.warning("设备 %s 已存在，内置设备网关将覆盖注册", device_id)

        settings = get_settings()
        existing = settings.devices.items.get(device_id)
        if existing is not None:
            settings.devices.items[device_id] = existing.model_copy(
                update={"status_timeout_seconds": instance.status_timeout_seconds}
            )
        else:
            settings.devices.items[device_id] = DeviceItemSettings(
                enabled=None,
                status_timeout_seconds=instance.status_timeout_seconds,
            )

        onboard_standard_device(
            device_id=device_id,
            vendor=profile.vendor,
            category=profile.category,
            device_type=profile.device_type,
            name=instance.name,
            location=instance.location,
            display_order=instance.display_order,
            timeout_seconds=instance.timeout_seconds,
            sim_mode=instance.sim,
        )
        register_inprocess_device(loaded, manager)
        invalidate_device_info_cache(device_id)
        self._registered_vendors[device_id] = profile.vendor

    def _unregister_device(self, device_id: str, vendor: str) -> None:
        """注销一台由内置网关注册的设备，保留运维本地配置的图片与启用开关。

        Args:
            device_id: 设备标识。
            vendor: 厂商标识。
        """
        unregister_inprocess_device(device_id)
        unregister_device(device_id)
        unregister_standard_device(device_id)
        invalidate_device_info_cache(device_id)
        item = get_settings().devices.items.pop(device_id, None)
        if item is not None and (item.image or item.enabled is not None):
            get_settings().devices.items[device_id] = item.model_copy(
                update={"status_timeout_seconds": None}
            )
        self._cleanup_unused_capabilities(vendor)

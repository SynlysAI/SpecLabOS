"""设备包契约：设备基类、任务上下文与任务类型声明。"""

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from threading import Event, Lock
from typing import Any, Callable

from app.device_gateway.errors import TaskCanceled

logger = logging.getLogger(__name__)

# 网关对每台设备都实现的标准动作，见 SLS-PR-01 第 2.7 节
GATEWAY_CAPABILITIES: tuple[str, ...] = (
    "task.create",
    "task.stop",
    "task.start",
    "task.list",
)
API_VERSION = "1.0"


@dataclass(frozen=True)
class DeviceProfile:
    """设备类型声明，来自设备包的 device.yaml。"""

    device_type: str
    vendor: str
    model: str
    category: str
    description: str = ""


@dataclass(frozen=True)
class DeviceInstance:
    """一台设备实例的配置。"""

    device_id: str
    package: str
    name: str = ""
    location: str = ""
    display_order: int | None = None
    sim: bool = False
    timeout_seconds: float = 30.0
    status_timeout_seconds: float | None = None
    endpoints: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class TaskTypeDeclaration:
    """@task_type 装饰器记在方法上的声明。"""

    task_type: str
    name: str
    params_schema: dict
    result_schema: dict | None
    description: str


@dataclass(frozen=True)
class TaskTypeSpec:
    """一种任务类型及其执行入口。"""

    task_type: str
    name: str
    params_schema: dict
    result_schema: dict | None
    description: str
    run: Callable[[dict, "TaskContext"], Any]


def task_type(
    task_type: str,
    *,
    name: str,
    params_schema: dict | None = None,
    result_schema: dict | None = None,
    description: str = "",
) -> Callable:
    """把设备类的一个方法登记为一种任务类型。

    被装饰的方法形如 def run(self, params: dict, task: TaskContext) -> dict，
    返回值是任务结果的 data，抛 TaskCanceled 表示任务被停止。

    Args:
        task_type: 任务类型标识。
        name: 显示名。
        params_schema: 任务参数的 JSON Schema。
        result_schema: 结果 data 的 JSON Schema。
        description: 说明。

    Returns:
        装饰器。
    """
    declaration = TaskTypeDeclaration(
        task_type=task_type,
        name=name,
        params_schema=params_schema or {"type": "object"},
        result_schema=result_schema,
        description=description,
    )

    def decorator(fn: Callable) -> Callable:
        """把声明挂在方法上。

        Args:
            fn: 被装饰的方法。

        Returns:
            原方法。
        """
        fn.__task_type_declaration__ = declaration
        return fn

    return decorator


def run_stop_callbacks(callbacks: list[Callable[[], None]]) -> None:
    """依次执行停止函数，单个失败不影响其余。

    Args:
        callbacks: 停止函数列表。
    """
    for callback in callbacks:
        try:
            callback()
        except Exception:  # noqa: BLE001 - 停止函数失败不掩盖停止请求本身
            logger.warning("停止函数执行失败", exc_info=True)


class TaskContext:
    """任务上下文：任务方法用它上报进度、等待和感知停止请求。"""

    def __init__(
        self,
        task_id: str,
        params: dict,
        on_progress: Callable[[int, str], None] | None = None,
    ) -> None:
        """初始化任务上下文。

        Args:
            task_id: 任务 ID。
            params: 任务参数。
            on_progress: 进度上报回调，入参是进度与当前步骤。
        """
        self._task_id = task_id
        self._params = params
        self._on_progress = on_progress
        self._cancel_event = Event()
        self._lock = Lock()
        self._stop_callbacks: list[Callable[[], None]] = []

    @property
    def task_id(self) -> str:
        """任务 ID。"""
        return self._task_id

    @property
    def params(self) -> dict:
        """任务参数。"""
        return self._params

    @property
    def cancel_requested(self) -> bool:
        """是否收到过停止请求。"""
        return self._cancel_event.is_set()

    def report(self, progress: int, step: str = "") -> None:
        """上报进度与当前步骤。

        Args:
            progress: 进度百分比，超出 0 到 100 的部分会被截断。
            step: 当前步骤说明。
        """
        if self._on_progress is not None:
            self._on_progress(max(0, min(100, int(progress))), step)

    def sleep(self, seconds: float) -> None:
        """等待一段时间，收到停止请求时立即结束。

        Args:
            seconds: 等待秒数。

        Raises:
            TaskCanceled: 等待期间收到停止请求。
        """
        if self._cancel_event.wait(max(float(seconds), 0.0)):
            raise TaskCanceled("任务被停止")

    def on_stop(self, callback: Callable[[], None]) -> None:
        """登记收到停止请求时要调用的函数，例如厂商的停止接口。

        已经收到过停止请求时，这个函数立即执行。

        Args:
            callback: 无参函数。
        """
        with self._lock:
            if not self._cancel_event.is_set():
                self._stop_callbacks.append(callback)
                return
        # 锁外执行，避免停止函数耗时或重入引发死锁
        run_stop_callbacks([callback])

    def raise_if_canceled(self) -> None:
        """收到停止请求时抛出 TaskCanceled。

        Raises:
            TaskCanceled: 已收到停止请求。
        """
        if self._cancel_event.is_set():
            raise TaskCanceled("任务被停止")

    def take_cancel(self) -> list[Callable[[], None]]:
        """置位停止标志并取走已登记的停止函数，不在此执行。

        Returns:
            已登记的停止函数列表；再次调用返回空列表。
        """
        with self._lock:
            self._cancel_event.set()
            callbacks = self._stop_callbacks
            self._stop_callbacks = []
            return callbacks

    def request_cancel(self) -> None:
        """发出停止请求：置位，并同步调用已登记的停止函数。"""
        run_stop_callbacks(self.take_cancel())


class Device(ABC):
    """设备包基类。设备包在 devices/<包名>/device.py 里继承它，一种任务类型一个方法。"""

    def __init__(self, instance: DeviceInstance, profile: DeviceProfile) -> None:
        """初始化设备。

        Args:
            instance: 这台设备的实例配置。
            profile: 设备类型声明。
        """
        self.instance = instance
        self.profile = profile
        self._task_types = self._collect_task_types()

    @property
    def device_id(self) -> str:
        """设备标识。"""
        return self.instance.device_id

    @abstractmethod
    def get_status(self) -> dict:
        """返回标准 3.1 节的设备状态对象。

        设备接口不可达时抛 DeviceUnreachable，设备侧异常抛 DeviceError。

        Returns:
            至少含 status 的字典，status 取 IDLE、BUSY、MAINTENANCE、ERROR。
        """

    def get_info(self) -> dict:
        """返回标准 4.1 节的设备信息。

        Returns:
            含设备信息、能力声明与任务类型清单的字典。
        """
        return {
            "device_id": self.device_id,
            "vendor": self.profile.vendor,
            "model": self.profile.model,
            "serial_number": self.instance.endpoints.get("serial_number", "unknown"),
            "firmware_version": "unknown",
            "api_version": API_VERSION,
            "capabilities": list(GATEWAY_CAPABILITIES),
            "task_types": [
                self._public_task_type(spec) for spec in self._task_types.values()
            ],
            "support_callback": False,
            "support_queue": False,
            "description": self.profile.description,
        }

    def task_types(self) -> dict[str, TaskTypeSpec]:
        """返回任务类型表，键是任务类型标识。

        Returns:
            任务类型表。
        """
        return dict(self._task_types)

    def list_files(self, task: dict) -> list[dict]:
        """返回一个任务的结果文件清单；默认没有文件。

        Args:
            task: 任务对象。

        Returns:
            标准 4.7.1 节的文件对象列表。
        """
        return []

    def read_file(self, task: dict, file_id: str) -> tuple[bytes, str]:
        """读取一个结果文件的内容；默认没有文件。

        Args:
            task: 任务对象。
            file_id: 文件 ID。

        Returns:
            （文件字节，媒体类型）。

        Raises:
            KeyError: 文件不存在。
        """
        raise KeyError(file_id)

    @staticmethod
    def _public_task_type(spec: TaskTypeSpec) -> dict:
        """把任务类型整理成设备信息里的条目。

        Args:
            spec: 任务类型。

        Returns:
            含 task_type、name、params_schema 的字典，有结果定义时带上 result_schema。
        """
        item = {
            "task_type": spec.task_type,
            "name": spec.name,
            "params_schema": spec.params_schema,
            "description": spec.description,
        }
        if spec.result_schema is not None:
            item["result_schema"] = spec.result_schema
        return item

    def _collect_task_types(self) -> dict[str, TaskTypeSpec]:
        """收集本设备用 @task_type 登记的任务类型。

        Returns:
            任务类型表。

        Raises:
            ValueError: 同一种任务类型被声明了两次。
        """
        specs: dict[str, TaskTypeSpec] = {}
        for attr_name in dir(type(self)):
            attribute = getattr(type(self), attr_name)
            declaration = getattr(attribute, "__task_type_declaration__", None)
            if declaration is None:
                continue
            if declaration.task_type in specs:
                raise ValueError(f"设备包重复声明了任务类型 {declaration.task_type}")
            specs[declaration.task_type] = TaskTypeSpec(
                task_type=declaration.task_type,
                name=declaration.name,
                params_schema=declaration.params_schema,
                result_schema=declaration.result_schema,
                description=declaration.description,
                run=getattr(self, attr_name),
            )
        return specs

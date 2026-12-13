"""PI 合成系统设备包：健康检查、启动、暂停、停止。"""

from app.device_gateway.device_base import (
    Device,
    DeviceInstance,
    DeviceProfile,
    TaskContext,
    task_type,
)
from app.device_gateway.envelope import now_text

from .simulator import PISimulator
from .vendor import PIClient


class PIDevice(Device):
    """PI 合成系统设备包。"""

    def __init__(self, instance: DeviceInstance, profile: DeviceProfile) -> None:
        """初始化 PI 设备。

        Args:
            instance: 设备实例配置，真实模式下 endpoints 需提供 base_url。
            profile: 设备类型声明。
        """
        super().__init__(instance, profile)
        self._client: PIClient | PISimulator = (
            PISimulator() if instance.sim else self._build_client(instance)
        )

    @staticmethod
    def _build_client(instance: DeviceInstance) -> PIClient:
        """按实例配置构造 PI 厂商客户端。

        Args:
            instance: 设备实例配置。

        Returns:
            PI 厂商客户端。

        Raises:
            ValueError: 缺少 endpoints.base_url。
        """
        base_url = str(
            instance.endpoints.get("base_url") or instance.endpoints.get("api") or ""
        ).strip()
        if not base_url:
            raise ValueError("PI 实例缺少 endpoints.base_url")
        return PIClient(
            base_url,
            instance.timeout_seconds,
            instance.status_timeout_seconds,
        )

    def get_status(self) -> dict:
        """调用健康检查接口并返回标准设备状态对象。

        Returns:
            设备状态对象。
        """
        result = self._client.probe()
        raw = str(result.get("device_status") or result.get("status") or "").lower()
        state = "ERROR" if raw in {"error", "failed", "failure"} else "IDLE"
        return {
            "device_id": self.device_id,
            "status": state,
            "current_task_id": None,
            "error": None,
            "components": [],
            "updated_at": now_text(),
        }

    @task_type("health_check", name="健康检查", description="检查 PI 服务健康状态")
    def health_check(self, params: dict, task: TaskContext) -> dict:
        """执行健康检查。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商接口响应。
        """
        return self._client.health_check()

    @task_type("power_on", name="启动", description="触发 PI 启动按钮")
    def power_on(self, params: dict, task: TaskContext) -> dict:
        """触发启动按钮。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商接口响应。
        """
        return self._client.power_on()

    @task_type("pause", name="暂停", description="触发 PI 暂停按钮")
    def pause(self, params: dict, task: TaskContext) -> dict:
        """触发暂停按钮。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商接口响应。
        """
        return self._client.pause()

    @task_type("power_off", name="停止", description="触发 PI 停止按钮")
    def power_off(self, params: dict, task: TaskContext) -> dict:
        """触发停止按钮。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商接口响应。
        """
        return self._client.power_off()

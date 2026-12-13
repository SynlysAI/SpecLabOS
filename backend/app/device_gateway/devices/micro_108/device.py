"""micro_108 微观表征设备包：检查状态、启动、停止。"""

from app.device_gateway.device_base import (
    Device,
    DeviceInstance,
    DeviceProfile,
    TaskContext,
    task_type,
)
from app.device_gateway.envelope import now_text

from .simulator import MicroCharacterizationSimulator
from .vendor import ACTION_KEY, MicroCharacterizationClient


class MicroCharacterizationDevice(Device):
    """微观表征设备包。"""

    def __init__(self, instance: DeviceInstance, profile: DeviceProfile) -> None:
        """初始化微观表征设备。

        Args:
            instance: 设备实例配置，真实模式下 endpoints 需提供 base_url。
            profile: 设备类型声明。
        """
        super().__init__(instance, profile)
        self._client: MicroCharacterizationClient | MicroCharacterizationSimulator = (
            MicroCharacterizationSimulator() if instance.sim else self._build_client(instance)
        )

    @staticmethod
    def _build_client(instance: DeviceInstance) -> MicroCharacterizationClient:
        """按实例配置构造微观表征厂商客户端。

        Args:
            instance: 设备实例配置。

        Returns:
            微观表征厂商客户端。

        Raises:
            ValueError: 缺少 endpoints.base_url。
        """
        base_url = str(
            instance.endpoints.get("base_url") or instance.endpoints.get("api") or ""
        ).strip()
        if not base_url:
            raise ValueError("micro_108 实例缺少 endpoints.base_url")
        return MicroCharacterizationClient(
            base_url,
            instance.timeout_seconds,
            instance.status_timeout_seconds,
        )

    def get_status(self) -> dict:
        """检查 Station 健康状态及 micro 工位加载情况。

        Returns:
            设备状态对象。
        """
        health = self._client.health_check()
        if not health.get("loaded"):
            return {
                "device_id": self.device_id,
                "status": "ERROR",
                "current_task_id": None,
                "error": {
                    "code": "E-STATION-NOT-LOADED",
                    "message": f"Station 未加载设备: {ACTION_KEY}",
                },
                "components": [],
                "updated_at": now_text(),
            }
        return {
            "device_id": self.device_id,
            "status": "IDLE",
            "current_task_id": None,
            "error": None,
            "components": [],
            "updated_at": now_text(),
        }

    @task_type("check_status", name="检查状态", description="查询 micro_108 当前状态")
    def check_status(self, params: dict, task: TaskContext) -> dict:
        """查询设备当前状态。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商接口响应。
        """
        return self._client.check_status()

    @task_type("power_on", name="启动", description="启动 micro_108")
    def power_on(self, params: dict, task: TaskContext) -> dict:
        """启动设备。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商接口响应。
        """
        return self._client.power_on()

    @task_type("power_off", name="停止", description="停止 micro_108")
    def power_off(self, params: dict, task: TaskContext) -> dict:
        """停止设备。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商接口响应。
        """
        return self._client.power_off()

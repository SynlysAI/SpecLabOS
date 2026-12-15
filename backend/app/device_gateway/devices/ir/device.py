"""IR 红外光谱仪设备包：当前仅提供模拟实现，后续接入真实接口时补充 vendor 模块。"""

from app.device_gateway.device_base import (
    Device,
    DeviceInstance,
    DeviceProfile,
    TaskContext,
    task_type,
)
from app.device_gateway.envelope import now_text

from .simulator import IRSimulator


class IRDevice(Device):
    """红外光谱仪设备包。"""

    def __init__(self, instance: DeviceInstance, profile: DeviceProfile) -> None:
        """初始化 IR 设备。

        Args:
            instance: 设备实例配置；当前未对接真实接口，需设 sim 为 True。
            profile: 设备类型声明。

        Raises:
            ValueError: 未启用模拟模式。
        """
        super().__init__(instance, profile)
        if not instance.sim:
            raise ValueError("IR 设备包尚未接入真实硬件接口，请在配置中设置 sim: true")
        self._client = IRSimulator(instance.device_id)

    def get_status(self) -> dict:
        """返回设备状态对象。

        Returns:
            设备状态对象。
        """
        self._client.probe()
        return {
            "device_id": self.device_id,
            "status": "IDLE",
            "current_task_id": None,
            "error": None,
            "components": [],
            "updated_at": now_text(),
        }

    @task_type("check_status", name="检查状态", description="查询 IR 当前状态")
    def check_status(self, params: dict, task: TaskContext) -> dict:
        """查询当前状态。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            执行响应。
        """
        return self._client.check_status(params)

    @task_type("power_on", name="启动", description="启动 IR 设备")
    def power_on(self, params: dict, task: TaskContext) -> dict:
        """启动设备。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            执行响应。
        """
        return self._client.power_on(params)

    @task_type("power_off", name="停止", description="停止 IR 设备")
    def power_off(self, params: dict, task: TaskContext) -> dict:
        """停止设备。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            执行响应。
        """
        return self._client.power_off(params)

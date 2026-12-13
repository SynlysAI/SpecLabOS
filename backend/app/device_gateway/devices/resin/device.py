"""Resin 树脂工作站设备包：多台树脂工作站共用此包，按实例配置区分地址。"""

from app.device_gateway.device_base import (
    Device,
    DeviceInstance,
    DeviceProfile,
    TaskContext,
    task_type,
)
from app.device_gateway.envelope import now_text

from .simulator import ResinSimulator
from .vendor import ResinClient

TRIGGER_GENERATE_SCHEMA = {
    "type": "object",
    "properties": {
        "experiment_plan": {
            "type": "string",
            "format": "textarea",
            "description": "实验方案文本",
        },
        "request_id": {"type": "string", "description": "可选请求标识"},
    },
    "required": ["experiment_plan"],
}
EXECUTE_PROCESS_SCHEMA = {
    "type": "object",
    "properties": {
        "request_id": {"type": "string", "description": "可选请求标识"},
    },
}


class ResinDevice(Device):
    """树脂工作站设备包。"""

    def __init__(self, instance: DeviceInstance, profile: DeviceProfile) -> None:
        """初始化 Resin 设备。

        Args:
            instance: 设备实例配置，真实模式下 endpoints 需提供 base_url。
            profile: 设备类型声明。
        """
        super().__init__(instance, profile)
        self._client: ResinClient | ResinSimulator = (
            ResinSimulator() if instance.sim else self._build_client(instance)
        )

    @staticmethod
    def _build_client(instance: DeviceInstance) -> ResinClient:
        """按实例配置构造 Resin 厂商客户端。

        Args:
            instance: 设备实例配置。

        Returns:
            Resin 厂商客户端。

        Raises:
            ValueError: 缺少 endpoints.base_url。
        """
        base_url = str(
            instance.endpoints.get("base_url") or instance.endpoints.get("api") or ""
        ).strip()
        if not base_url:
            raise ValueError("Resin 实例缺少 endpoints.base_url")
        return ResinClient(base_url, instance.timeout_seconds)

    def get_status(self) -> dict:
        """探测服务端口，返回设备状态对象。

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

    @task_type("health_check", name="健康检查", description="检查 Resin 工作站健康状态")
    def health_check(self, params: dict, task: TaskContext) -> dict:
        """执行健康检查。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商接口响应。
        """
        return self._client.health_check()

    @task_type(
        "trigger_generate",
        name="触发解析",
        params_schema=TRIGGER_GENERATE_SCHEMA,
        description="触发 Resin 解析实验方案",
    )
    def trigger_generate(self, params: dict, task: TaskContext) -> dict:
        """触发解析实验方案。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商接口响应。
        """
        return self._client.trigger_generate(
            params["experiment_plan"],
            params.get("request_id"),
        )

    @task_type(
        "execute_process",
        name="执行流程",
        params_schema=EXECUTE_PROCESS_SCHEMA,
        description="执行 Resin 工艺流程",
    )
    def execute_process(self, params: dict, task: TaskContext) -> dict:
        """执行工艺流程。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商接口响应。
        """
        return self._client.execute_process(params.get("request_id"))

    @task_type(
        "get_experiment_status",
        name="查询流程状态",
        description="查询 Resin 流程执行状态",
    )
    def get_experiment_status(self, params: dict, task: TaskContext) -> dict:
        """查询流程状态。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商接口响应。
        """
        return self._client.get_experiment_status()

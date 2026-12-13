"""NMR 核磁共振仪设备包：原六个动作各是一种瞬时任务。"""

from app.device_gateway.device_base import (
    Device,
    DeviceInstance,
    DeviceProfile,
    TaskContext,
    task_type,
)
from app.device_gateway.envelope import now_text

from .simulator import NMRSimulator
from .vendor import NMRClient

UPLOAD_TASK_INFO_SCHEMA = {
    "type": "object",
    "properties": {
        "task_info": {"type": "array", "description": "核磁任务参数列表"},
    },
    "required": ["task_info"],
}
BATCH_ID_SCHEMA = {
    "type": "object",
    "properties": {
        "batch_id": {"type": "number", "description": "核磁批次编号"},
    },
    "required": ["batch_id"],
}
CHANGE_PARAMS_SCHEMA = {
    "type": "object",
    "properties": {
        "stamp": {"type": "number", "description": "参数时间戳或批次标识"},
        "params": {"type": "array", "description": "参数名与参数值列表"},
    },
    "required": ["stamp", "params"],
}
AGV_INTERACT_SCHEMA = {
    "type": "object",
    "properties": {
        "payload": {"type": "object", "description": "AGV 请求参数"},
    },
}


class NMRDevice(Device):
    """核磁共振仪设备包。"""

    def __init__(self, instance: DeviceInstance, profile: DeviceProfile) -> None:
        """初始化 NMR 设备。

        Args:
            instance: 设备实例配置，真实模式下 endpoints 需提供 base_url。
            profile: 设备类型声明。
        """
        super().__init__(instance, profile)
        self._client: NMRClient | NMRSimulator = (
            NMRSimulator() if instance.sim else self._build_client(instance)
        )

    @staticmethod
    def _build_client(instance: DeviceInstance) -> NMRClient:
        """按实例配置构造 NMR 厂商客户端。

        Args:
            instance: 设备实例配置。

        Returns:
            NMR 厂商客户端。

        Raises:
            ValueError: 缺少 endpoints.base_url。
        """
        base_url = str(
            instance.endpoints.get("base_url") or instance.endpoints.get("api") or ""
        ).strip()
        if not base_url:
            raise ValueError("NMR 实例缺少 endpoints.base_url")
        return NMRClient(base_url, instance.timeout_seconds)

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

    @task_type(
        "upload_task_info",
        name="下发检测参数",
        params_schema=UPLOAD_TASK_INFO_SCHEMA,
        description="向 NMR 服务提交 task_info 参数列表",
    )
    def upload_task_info(self, params: dict, task: TaskContext) -> dict:
        """下发核磁检测参数。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商接口响应。
        """
        return self._client.upload_task_info(params["task_info"])

    @task_type(
        "start_task",
        name="开始任务",
        params_schema=BATCH_ID_SCHEMA,
        description="启动指定 batch_id 的核磁任务",
    )
    def start_task(self, params: dict, task: TaskContext) -> dict:
        """启动核磁任务。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商接口响应。
        """
        return self._client.start_task(params["batch_id"])

    @task_type(
        "get_task_status",
        name="查询任务状态",
        params_schema=BATCH_ID_SCHEMA,
        description="查询指定 batch_id 的核磁任务状态",
    )
    def get_task_status(self, params: dict, task: TaskContext) -> dict:
        """查询核磁任务状态。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商接口响应。
        """
        return self._client.get_task_status(params["batch_id"])

    @task_type(
        "list_templates",
        name="查询模板",
        description="查询 NMR 模板列表",
    )
    def list_templates(self, params: dict, task: TaskContext) -> dict:
        """查询模板列表。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商接口响应。
        """
        return self._client.list_templates()

    @task_type(
        "change_params",
        name="修改运行参数",
        params_schema=CHANGE_PARAMS_SCHEMA,
        description="修改 NMR 参数时间戳和参数列表",
    )
    def change_params(self, params: dict, task: TaskContext) -> dict:
        """修改运行参数。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商接口响应。
        """
        return self._client.change_params(params["stamp"], params["params"])

    @task_type(
        "agv_interact",
        name="AGV 交互",
        params_schema=AGV_INTERACT_SCHEMA,
        description="执行 NMR AGV 上下料交互",
    )
    def agv_interact(self, params: dict, task: TaskContext) -> dict:
        """执行 AGV 交互。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商接口响应。
        """
        return self._client.agv_interact(params.get("payload"))

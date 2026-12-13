"""GPC 凝胶渗透色谱仪设备包：原七个动作各是一种瞬时任务。"""

from app.device_gateway.device_base import (
    Device,
    DeviceInstance,
    DeviceProfile,
    TaskContext,
    task_type,
)
from app.device_gateway.envelope import now_text

from .simulator import GPCSimulator
from .vendor import GPCClient

UPLOAD_TASK_DATA_SCHEMA = {
    "type": "object",
    "properties": {
        "task_data": {"type": "array", "description": "任务数据列表"},
    },
    "required": ["task_data"],
}


class GPCDevice(Device):
    """凝胶渗透色谱仪设备包。"""

    def __init__(self, instance: DeviceInstance, profile: DeviceProfile) -> None:
        """初始化 GPC 设备。

        Args:
            instance: 设备实例配置，真实模式下 endpoints 需提供 base_url。
            profile: 设备类型声明。
        """
        super().__init__(instance, profile)
        self._client: GPCClient | GPCSimulator = (
            GPCSimulator() if instance.sim else self._build_client(instance)
        )

    @staticmethod
    def _build_client(instance: DeviceInstance) -> GPCClient:
        """按实例配置构造 GPC 厂商客户端。

        Args:
            instance: 设备实例配置。

        Returns:
            GPC 厂商客户端。

        Raises:
            ValueError: 缺少 endpoints.base_url。
        """
        base_url = str(
            instance.endpoints.get("base_url") or instance.endpoints.get("api") or ""
        ).strip()
        if not base_url:
            raise ValueError("GPC 实例缺少 endpoints.base_url")
        return GPCClient(base_url, instance.timeout_seconds)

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

    @task_type("initialize", name="初始化", description="调用 GPC 初始化动作")
    def initialize(self, params: dict, task: TaskContext) -> dict:
        """执行初始化。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商接口响应。
        """
        return self._client.device_action("初始化")

    @task_type("pause", name="暂停", description="调用 GPC 暂停动作")
    def pause(self, params: dict, task: TaskContext) -> dict:
        """执行暂停。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商接口响应。
        """
        return self._client.device_action("暂停")

    @task_type("reset", name="复位", description="调用 GPC 复位动作")
    def reset(self, params: dict, task: TaskContext) -> dict:
        """执行复位。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商接口响应。
        """
        return self._client.device_action("复位")

    @task_type("start_project", name="启动项目", description="启动 GPC 当前项目")
    def start_project(self, params: dict, task: TaskContext) -> dict:
        """启动当前项目。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商接口响应。
        """
        return self._client.start_project()

    @task_type(
        "get_device_status_detail",
        name="查询设备明细状态",
        description="查询 GPC 耗材与模块状态",
    )
    def get_device_status_detail(self, params: dict, task: TaskContext) -> dict:
        """查询设备明细状态。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商接口响应。
        """
        return self._client.get_device_status_detail()

    @task_type(
        "get_current_tasks",
        name="获取当前批次记录",
        description="获取 GPC 当前批次记录数据",
    )
    def get_current_tasks(self, params: dict, task: TaskContext) -> dict:
        """获取当前批次记录。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商接口响应。
        """
        return self._client.get_current_tasks()

    @task_type(
        "upload_task_data",
        name="上传任务数据",
        params_schema=UPLOAD_TASK_DATA_SCHEMA,
        description="上传 GPC 批次任务数据",
    )
    def upload_task_data(self, params: dict, task: TaskContext) -> dict:
        """上传批次任务数据。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商接口响应。
        """
        return self._client.upload_task_data(params["task_data"])

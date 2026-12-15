"""Raman 拉曼光谱仪设备包：现有三个动作各是一种瞬时任务。"""

from app.device_gateway.device_base import (
    Device,
    DeviceInstance,
    DeviceProfile,
    TaskContext,
    task_type,
)
from app.device_gateway.envelope import now_text

from .simulator import RamanSimulator
from .vendor import RamanClient

CAPTURE_SCHEMA = {
    "type": "object",
    "properties": {
        "req_id": {"type": "string", "description": "请求编号"},
        "capture": {"type": "object", "description": "采集任务 body 参数"},
    },
    "required": ["req_id", "capture"],
}
FOCUS_SCHEMA = {
    "type": "object",
    "properties": {
        "rt": {"type": "number", "description": "上限"},
        "rb": {"type": "number", "description": "下限"},
        "s": {"type": "number", "description": "步长"},
    },
    "required": ["rt", "rb", "s"],
}
GET_RESULT_SCHEMA = {
    "type": "object",
    "properties": {"req_id": {"type": "string", "description": "请求编号"}},
    "required": ["req_id"],
}


class RamanDevice(Device):
    """拉曼光谱仪：采集、镜头对焦、查询任务结果，都是调一次厂商接口就完成的瞬时任务。"""

    def __init__(self, instance: DeviceInstance, profile: DeviceProfile) -> None:
        """初始化 Raman 设备。

        Args:
            instance: 这台设备的实例配置，endpoints 里要有 capture_base_url 与 result_base_url。
            profile: 设备类型声明。

        Raises:
            ValueError: 不是模拟模式，却缺少接口地址。
        """
        super().__init__(instance, profile)
        self._client: RamanClient | RamanSimulator = (
            RamanSimulator() if instance.sim else self._build_client(instance)
        )

    def get_status(self) -> dict:
        """端口探测两个接口地址；任一可达为空闲，都不可达抛 DeviceUnreachable。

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

    @task_type("capture", name="采集", params_schema=CAPTURE_SCHEMA, description="下发采集任务，厂商响应原样作为结果")
    def capture(self, params: dict, task: TaskContext) -> dict:
        """下发采集任务。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商的 JSON 响应。
        """
        return self._client.capture(params["req_id"], params["capture"])

    @task_type("camera_focus", name="镜头对焦", params_schema=FOCUS_SCHEMA, description="执行镜头自动对焦")
    def camera_focus(self, params: dict, task: TaskContext) -> dict:
        """执行镜头自动对焦。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商的 JSON 响应。
        """
        return self._client.camera_focus(params["rt"], params["rb"], params["s"])

    @task_type("get_result", name="查询任务结果", params_schema=GET_RESULT_SCHEMA, description="查询一次采集的状态或结果")
    def get_result(self, params: dict, task: TaskContext) -> dict:
        """查询一次采集的状态或结果。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商的 JSON 响应。
        """
        return self._client.get_result(params["req_id"])

    @staticmethod
    def _build_client(instance: DeviceInstance) -> RamanClient:
        """按实例配置构造厂商客户端。

        Args:
            instance: 这台设备的实例配置。

        Returns:
            厂商客户端。

        Raises:
            ValueError: 缺少接口地址。
        """
        capture_base_url = str(instance.endpoints.get("capture_base_url") or "").strip()
        result_base_url = str(instance.endpoints.get("result_base_url") or "").strip()
        if not capture_base_url or not result_base_url:
            raise ValueError(
                "Raman 实例缺少 endpoints.capture_base_url 或 endpoints.result_base_url"
            )
        return RamanClient(capture_base_url, result_base_url, instance.timeout_seconds)

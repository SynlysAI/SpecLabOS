"""LCMS 液相色谱质谱联用仪设备包。

当前动作接口仍沿用迁移前的模拟实现；非模拟模式下按配置的 base_url 做真实 TCP 端口探活，
与原平台的状态探测口径保持一致，后续对接真实控制接口时在 vendor 模块中补齐。
"""

import socket
from urllib.parse import urlsplit

from app.device_gateway.device_base import (
    Device,
    DeviceInstance,
    DeviceProfile,
    TaskContext,
    task_type,
)
from app.device_gateway.envelope import now_text
from app.device_gateway.errors import DeviceUnreachable

from .simulator import LCMSSimulator

CONNECT_TIMEOUT_SECONDS = 1.0


class LCMSDevice(Device):
    """液相色谱质谱联用仪设备包。"""

    def __init__(self, instance: DeviceInstance, profile: DeviceProfile) -> None:
        """初始化 LCMS 设备。

        Args:
            instance: 设备实例配置；非模拟模式下用 endpoints.base_url 做端口探活。
            profile: 设备类型声明。
        """
        super().__init__(instance, profile)
        self._client = LCMSSimulator(instance.device_id)
        self._probe_url = str(
            instance.endpoints.get("base_url") or instance.endpoints.get("api") or ""
        ).strip()

    @staticmethod
    def _port_open(url: str, timeout: float) -> bool:
        """探测地址的 TCP 端口是否可达。

        Args:
            url: 服务基础地址。
            timeout: 超时时间（秒）。

        Returns:
            端口可达时返回 True。

        Raises:
            DeviceUnreachable: 地址不合法。
        """
        try:
            parts = urlsplit(url if "//" in url else f"//{url}", scheme="http")
            host = parts.hostname or "127.0.0.1"
            port = parts.port or (443 if parts.scheme == "https" else 80)
        except ValueError as exc:
            raise DeviceUnreachable(f"接口地址不合法：{url}") from exc
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            return False

    def get_status(self) -> dict:
        """返回设备状态对象；非模拟模式下对 base_url 做 TCP 端口探测。

        Returns:
            设备状态对象。

        Raises:
            DeviceUnreachable: 非模拟模式下未配置地址或端口不可达。
        """
        if self.instance.sim:
            self._client.probe()
        else:
            timeout = self.instance.status_timeout_seconds or CONNECT_TIMEOUT_SECONDS
            if not self._probe_url or not self._port_open(self._probe_url, timeout):
                raise DeviceUnreachable(f"设备接口不可达：{self._probe_url or '未配置 base_url'}")
        return {
            "device_id": self.device_id,
            "status": "IDLE",
            "current_task_id": None,
            "error": None,
            "components": [],
            "updated_at": now_text(),
        }

    @task_type("check_status", name="检查状态", description="查询 LCMS 当前状态")
    def check_status(self, params: dict, task: TaskContext) -> dict:
        """查询当前状态。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            执行响应。
        """
        return self._client.check_status(params)

    @task_type("power_on", name="启动", description="启动 LCMS 设备")
    def power_on(self, params: dict, task: TaskContext) -> dict:
        """启动设备。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            执行响应。
        """
        return self._client.power_on(params)

    @task_type("power_off", name="停止", description="停止 LCMS 设备")
    def power_off(self, params: dict, task: TaskContext) -> dict:
        """停止设备。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            执行响应。
        """
        return self._client.power_off(params)

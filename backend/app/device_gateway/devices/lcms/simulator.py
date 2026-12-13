"""LCMS 液相色谱质谱联用仪的模拟实现。"""


class LCMSSimulator:
    """LCMS 模拟后端：当前尚未对接真实厂商接口，返回与迁移前一致的模拟结果。"""

    def __init__(self, device_id: str) -> None:
        """初始化模拟后端。

        Args:
            device_id: 设备标识。
        """
        self._device_id = device_id

    def probe(self) -> None:
        """模拟设备总是可达。"""

    def check_status(self, params: dict) -> dict:
        """模拟查询状态。

        Args:
            params: 任务参数。

        Returns:
            模拟响应。
        """
        return self._build_result("check_status", params)

    def power_on(self, params: dict) -> dict:
        """模拟启动。

        Args:
            params: 任务参数。

        Returns:
            模拟响应。
        """
        return self._build_result("power_on", params)

    def power_off(self, params: dict) -> dict:
        """模拟停止。

        Args:
            params: 任务参数。

        Returns:
            模拟响应。
        """
        return self._build_result("power_off", params)

    def _build_result(self, action_name: str, params: dict) -> dict:
        """构造模拟结果字典。

        Args:
            action_name: 动作名称。
            params: 参数。

        Returns:
            模拟执行结果。
        """
        return {
            "device": self._device_id,
            "action": action_name,
            "status": "completed",
            "response": params,
            "sim": True,
        }

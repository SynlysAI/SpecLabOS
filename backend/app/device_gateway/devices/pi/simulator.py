"""PI 合成系统的模拟实现，对外方法与 PIClient 一致。"""


class PISimulator:
    """PI 模拟后端：不连硬件，各动作返回模拟成功响应。"""

    def probe(self) -> dict:
        """模拟健康检查。

        Returns:
            模拟健康响应。
        """
        return {"status": "idle", "sim": True}

    def health_check(self) -> dict:
        """模拟健康检查任务。

        Returns:
            模拟响应。
        """
        return {"status": "healthy", "sim": True}

    def power_on(self) -> dict:
        """模拟启动。

        Returns:
            模拟响应。
        """
        return {"status": "started", "sim": True}

    def pause(self) -> dict:
        """模拟暂停。

        Returns:
            模拟响应。
        """
        return {"status": "paused", "sim": True}

    def power_off(self) -> dict:
        """模拟停止。

        Returns:
            模拟响应。
        """
        return {"status": "stopped", "sim": True}

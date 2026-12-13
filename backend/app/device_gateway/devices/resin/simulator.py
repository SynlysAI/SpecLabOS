"""Resin 树脂工作站的模拟实现，对外方法与 ResinClient 一致。"""


class ResinSimulator:
    """Resin 模拟后端：不连硬件，所有动作返回模拟成功响应。"""

    def probe(self) -> None:
        """模拟设备总是可达。"""

    def health_check(self) -> dict:
        """模拟健康检查。

        Returns:
            模拟响应。
        """
        return {"status": "healthy", "sim": True}

    def trigger_generate(
        self,
        experiment_plan: str,
        request_id: str | None = None,
    ) -> dict:
        """模拟触发解析实验方案。

        Args:
            experiment_plan: 实验方案文本。
            request_id: 可选请求标识。

        Returns:
            模拟响应。
        """
        return {
            "status": "generated",
            "request_id": request_id or "sim-req",
            "plan_length": len(experiment_plan),
            "sim": True,
        }

    def execute_process(self, request_id: str | None = None) -> dict:
        """模拟执行工艺流程。

        Args:
            request_id: 可选请求标识。

        Returns:
            模拟响应。
        """
        return {
            "status": "executing",
            "request_id": request_id or "sim-req",
            "sim": True,
        }

    def get_experiment_status(self) -> dict:
        """模拟查询流程状态。

        Returns:
            模拟响应。
        """
        return {"status": "idle", "sim": True}

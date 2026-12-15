"""GPC 凝胶渗透色谱仪的模拟实现，对外方法与 GPCClient 一致。"""

from typing import Any


class GPCSimulator:
    """GPC 模拟后端：不连硬件，所有任务返回模拟成功响应。"""

    def probe(self) -> None:
        """模拟设备总是可达。"""

    def device_action(self, action: str) -> dict:
        """模拟设备动作。

        Args:
            action: 动作名称。

        Returns:
            模拟响应。
        """
        return {"code": 0, "action": action, "status": "ok", "sim": True}

    def start_project(self) -> dict:
        """模拟启动项目。

        Returns:
            模拟响应。
        """
        return {"code": 0, "status": "project_started", "sim": True}

    def get_device_status_detail(self) -> dict:
        """模拟查询设备明细状态。

        Returns:
            模拟响应。
        """
        return {"code": 0, "device_status": "idle", "sim": True}

    def get_current_tasks(self) -> dict:
        """模拟获取当前批次记录。

        Returns:
            模拟响应。
        """
        return {"code": 0, "tasks": [], "sim": True}

    def upload_task_data(self, task_data: list[Any]) -> dict:
        """模拟上传批次任务数据。

        Args:
            task_data: 任务数据列表。

        Returns:
            模拟响应。
        """
        return {"code": 0, "uploaded": len(task_data), "sim": True}

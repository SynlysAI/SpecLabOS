"""NMR 设备的模拟实现，对外方法与 NMRClient 一致。"""

from typing import Any


class NMRSimulator:
    """NMR 模拟后端：不连硬件，所有任务返回模拟成功响应。"""

    def probe(self) -> None:
        """模拟设备总是可达。"""

    def upload_task_info(self, task_info: list[Any]) -> dict:
        """模拟下发检测参数。

        Args:
            task_info: 核磁任务参数列表。

        Returns:
            模拟响应。
        """
        return {"code": 0, "msg": "success", "task_count": len(task_info), "sim": True}

    def start_task(self, batch_id: Any) -> dict:
        """模拟启动任务。

        Args:
            batch_id: 核磁批次编号。

        Returns:
            模拟响应。
        """
        return {"code": 0, "msg": "started", "batch_id": batch_id, "sim": True}

    def get_task_status(self, batch_id: Any) -> dict:
        """模拟查询任务状态。

        Args:
            batch_id: 核磁批次编号。

        Returns:
            模拟响应。
        """
        return {
            "code": 0,
            "batch_id": batch_id,
            "status": "completed",
            "sim": True,
        }

    def list_templates(self) -> dict:
        """模拟查询模板列表。

        Returns:
            模拟响应。
        """
        return {"code": 0, "templates": ["1H_standard", "13C_standard"], "sim": True}

    def change_params(self, stamp: Any, params: list[Any]) -> dict:
        """模拟修改运行参数。

        Args:
            stamp: 参数时间戳或批次标识。
            params: 参数列表。

        Returns:
            模拟响应。
        """
        return {
            "code": 0,
            "stamp": stamp,
            "updated": len(params),
            "sim": True,
        }

    def agv_interact(self, payload: dict[str, Any] | None = None) -> dict:
        """模拟 AGV 上下料交互。

        Args:
            payload: AGV 请求参数。

        Returns:
            模拟响应。
        """
        return {"code": 0, "msg": "ok", "payload": payload or {}, "sim": True}

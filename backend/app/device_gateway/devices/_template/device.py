"""设备包模板：复制本目录后按实际设备改写。

设备包只用两种导入：契约从 app.device_gateway.device_base 等模块导入，包内其它模块用相对导入。
"""

from app.device_gateway.device_base import (
    Device,
    DeviceInstance,
    DeviceProfile,
    TaskContext,
    task_type,
)
from app.device_gateway.envelope import now_text
from app.device_gateway.errors import DeviceError

from .simulator import DemoSimulator

MEASURE_SCHEMA = {
    "type": "object",
    "properties": {
        "sample": {"type": "string", "description": "样品名称"},
        "scans": {
            "type": "integer",
            "minimum": 1,
            "maximum": 100,
            "default": 10,
            "description": "扫描次数",
        },
    },
    "required": ["sample"],
}
LONG_RUN_SCHEMA = {
    "type": "object",
    "properties": {
        "seconds": {
            "type": "number",
            "minimum": 0.1,
            "maximum": 60,
            "default": 2,
            "description": "运行秒数",
        },
    },
}


class DemoDevice(Device):
    """示例设备：演示瞬时任务、耗时任务、失败与结果文件的写法。"""

    # 结果文件定义：文件 ID、文件名模板、格式、媒体类型、内容模板；task_id 由模板填充
    _FILES: tuple[tuple[str, str, str, str, str], ...] = (
        ("F-0001", "{task_id}-result.csv", "csv", "text/csv", "task,{task_id}\nstatus,COMPLETED\n"),
        ("F-0002", "{task_id}-测量报告.txt", "txt", "text/plain", "{task_id} 测量报告\n结果正常\n"),
    )

    def __init__(self, instance: DeviceInstance, profile: DeviceProfile) -> None:
        """初始化示例设备。

        Args:
            instance: 这台设备的实例配置。
            profile: 设备类型声明。
        """
        super().__init__(instance, profile)
        self._client = DemoSimulator()

    def get_status(self) -> dict:
        """返回设备状态；示例设备总是空闲。"""
        return {
            "device_id": self.device_id,
            "status": "IDLE",
            "current_task_id": None,
            "error": None,
            "components": [],
            "updated_at": now_text(),
        }

    @task_type("measure", name="测量", params_schema=MEASURE_SCHEMA, description="瞬时任务：调一次设备就拿到结果")
    def measure(self, params: dict, task: TaskContext) -> dict:
        """测量一个样品。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            测量结果。
        """
        return self._client.measure(params["sample"], int(params.get("scans") or 10))

    @task_type("long_run", name="长时间运行", params_schema=LONG_RUN_SCHEMA, description="耗时任务：循环轮询，直到结束或被停止")
    def long_run(self, params: dict, task: TaskContext) -> dict:
        """运行一段时间，每一步上报进度；收到停止请求时 sleep 会抛 TaskCanceled。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            运行结果。
        """
        seconds = float(params.get("seconds") or 2)
        steps = 10
        for step in range(1, steps + 1):
            task.report(step * 100 // steps, f"第 {step} 步")
            task.sleep(seconds / steps)
        return {"done": True, "seconds": seconds}

    @task_type("fail", name="必然失败", description="演示设备侧业务错误如何上报")
    def fail(self, params: dict, task: TaskContext) -> dict:
        """演示失败：抛 DeviceError，任务记为失败并带上原因。"""
        raise DeviceError("示例故障：缺试剂")

    @task_type("export_report", name="导出报告", description="演示结果文件：英文名与中文名各一个")
    def export_report(self, params: dict, task: TaskContext) -> dict:
        """生成两份结果文件后立即返回。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            文件数量。
        """
        task.report(50, "生成报告")
        return {"files": 2}

    def list_files(self, task: dict) -> list[dict]:
        """列出任务的结果文件。

        测量任务带一个英文名文件；导出报告任务带英文名与中文名各一个；其它任务没有文件。

        Args:
            task: 任务对象。

        Returns:
            标准 4.7.1 节的文件对象列表。
        """
        if task.get("task_type") == "measure":
            file_ids = ("F-0001",)
        elif task.get("task_type") == "export_report":
            file_ids = ("F-0001", "F-0002")
        else:
            return []
        created_at = task.get("ended_at") or now_text()
        return [
            {
                "file_id": file_id,
                "name": name_template.format(task_id=task["task_id"]),
                "format": file_format,
                "size": len(content_template.format(task_id=task["task_id"]).encode("utf-8")),
                "category": "report",
                "checksum": None,
                "created_at": created_at,
            }
            for file_id, name_template, file_format, _media_type, content_template in self._FILES
            if file_id in file_ids
        ]

    def read_file(self, task: dict, file_id: str) -> tuple[bytes, str]:
        """读取一个结果文件。

        Args:
            task: 任务对象。
            file_id: 文件 ID。

        Returns:
            （文件字节，媒体类型）。

        Raises:
            KeyError: 文件不存在。
        """
        allowed_ids = {item["file_id"] for item in self.list_files(task)}
        if file_id not in allowed_ids:
            raise KeyError(file_id)
        for known_id, _name_template, _file_format, media_type, content_template in self._FILES:
            if known_id == file_id:
                content = content_template.format(task_id=task["task_id"]).encode("utf-8")
                return content, media_type
        raise KeyError(file_id)

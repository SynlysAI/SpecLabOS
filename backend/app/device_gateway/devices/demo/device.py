"""演示设备包：按标准接口行为工作的纯模拟设备。

四种任务类型覆盖调试演示需要的全部场景：
瞬时任务（measure）、耗时任务（long_run，带进度且可停止）、
必然失败（fail）与带结果文件的任务（export_report）。
"""

import time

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
            "maximum": 600,
            "default": 10,
            "description": "运行秒数",
        },
    },
}
EXPORT_REPORT_SCHEMA = {
    "type": "object",
    "properties": {
        "sample": {
            "type": "string",
            "default": "演示样品",
            "description": "写进报告标题的样品名",
        },
    },
}

# 结果文件定义：文件 ID、文件名模板、格式、媒体类型、内容模板；task_id 由模板填充
FILES: tuple[tuple[str, str, str, str, str], ...] = (
    ("F-0001", "{task_id}-result.csv", "csv", "text/csv", "task,{task_id}\nstatus,COMPLETED\n"),
    ("F-0002", "{task_id}-report.txt", "txt", "text/plain", "{task_id} 测量报告\n结果正常\n"),
)


class DemoDevice(Device):
    """演示设备：纯模拟，不连硬件，所有任务按参数返回可预期的结果。"""

    def __init__(self, instance: DeviceInstance, profile: DeviceProfile) -> None:
        """初始化演示设备。

        Args:
            instance: 这台设备的实例配置。
            profile: 设备类型声明。
        """
        super().__init__(instance, profile)
        self._client = DemoSimulator()

    @staticmethod
    def _file_object(
        task_id: str, definition: tuple[str, str, str, str, str], created_at: str
    ) -> dict:
        """把一条文件定义整理成标准文件对象。

        Args:
            task_id: 任务 ID。
            definition: 文件定义元组。
            created_at: 文件创建时间。

        Returns:
            标准 4.7.1 节的文件对象。
        """
        file_id, name_template, file_format, _media_type, content_template = definition
        content = content_template.format(task_id=task_id)
        return {
            "file_id": file_id,
            "name": name_template.format(task_id=task_id),
            "format": file_format,
            "size": len(content.encode("utf-8")),
            "category": "report",
            "checksum": None,
            "created_at": created_at,
        }

    def get_status(self) -> dict:
        """返回设备状态；演示设备总是空闲。"""
        return {
            "device_id": self.device_id,
            "status": "IDLE",
            "current_task_id": None,
            "error": None,
            "components": [],
            "updated_at": now_text(),
        }

    @task_type("measure", name="测量", params_schema=MEASURE_SCHEMA, description="瞬时任务：下发后立即完成并返回结果")
    def measure(self, params: dict, task: TaskContext) -> dict:
        """测量一个样品，立即返回。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            测量结果。
        """
        return self._client.measure(params["sample"], int(params.get("scans") or 10))

    @task_type(
        "long_run",
        name="长时间运行",
        params_schema=LONG_RUN_SCHEMA,
        description="耗时任务：按秒数分 10 步上报进度，等待期间收到停止请求会记为已取消",
    )
    def long_run(self, params: dict, task: TaskContext) -> dict:
        """运行一段时间，每一步上报进度；收到停止请求时 sleep 会抛 TaskCanceled。

        这个任务适合演示「仅创建 → 启动 → 查询状态 → 取结果」的完整生命周期。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            运行结果。
        """
        seconds = float(params.get("seconds") or 10)
        steps = 10
        started = time.monotonic()
        self._client.begin_run(task.task_id)
        for step in range(1, steps + 1):
            task.report(step * 100 // steps, f"第 {step}/{steps} 步")
            task.sleep(seconds / steps)
        return self._client.finish_run(task.task_id, time.monotonic() - started, steps)

    @task_type("fail", name="必然失败", description="演示设备侧业务错误如何上报：任务记为 FAILED 并带原因")
    def fail(self, params: dict, task: TaskContext) -> dict:
        """演示失败：抛 DeviceError，任务记为失败并带上原因。"""
        raise DeviceError("示例故障：缺试剂")

    @task_type("export_report", name="导出报告", params_schema=EXPORT_REPORT_SCHEMA, description="结果文件：生成 CSV 与文本报告各一份，可下载")
    def export_report(self, params: dict, task: TaskContext) -> dict:
        """生成两份结果文件后返回。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            文件数量与文件名。
        """
        task.report(50, "生成报告")
        return self._client.build_report(
            task.task_id, str(params.get("sample") or "演示样品")
        )

    def list_files(self, task: dict) -> list[dict]:
        """列出任务的结果文件。

        只有导出报告任务带文件：英文名 CSV 与中文名文本各一个。

        Args:
            task: 任务对象。

        Returns:
            标准 4.7.1 节的文件对象列表。
        """
        if task.get("task_type") != "export_report":
            return []
        created_at = task.get("ended_at") or now_text()
        return [
            self._file_object(task["task_id"], definition, created_at)
            for definition in FILES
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
        for definition in FILES:
            if definition[0] == file_id:
                content = definition[4].format(task_id=task["task_id"])
                return content.encode("utf-8"), definition[3]
        raise KeyError(file_id)

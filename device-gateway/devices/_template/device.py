"""设备包模板：复制本目录后按实际设备改写。

设备包只用两种导入：契约从 gateway.device_base 等模块导入，包内其它模块用相对导入。
"""

from gateway.device_base import (
    Device,
    DeviceInstance,
    DeviceProfile,
    TaskContext,
    task_type,
)
from gateway.envelope import now_text
from gateway.errors import DeviceError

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

    def list_files(self, task: dict) -> list[dict]:
        """测量任务带一个结果文件，其它任务没有文件。

        Args:
            task: 任务对象。

        Returns:
            文件对象列表。
        """
        if task.get("task_type") != "measure":
            return []
        return [
            {
                "file_id": "F-0001",
                "name": f"{task['task_id']}-result.csv",
                "format": "csv",
                "size": 32,
                "category": "report",
                "checksum": None,
                "created_at": task.get("ended_at") or now_text(),
            }
        ]

    def read_file(self, task: dict, file_id: str) -> tuple[bytes, str]:
        """读取结果文件。

        Args:
            task: 任务对象。
            file_id: 文件 ID。

        Returns:
            （文件字节，媒体类型）。

        Raises:
            KeyError: 文件不存在。
        """
        if file_id != "F-0001":
            raise KeyError(file_id)
        content = f"task,{task['task_id']}\nstatus,COMPLETED\n".encode("utf-8")
        return content, "text/csv"

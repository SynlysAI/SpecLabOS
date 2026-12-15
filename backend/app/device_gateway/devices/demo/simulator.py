"""演示设备的模拟后端，不连任何硬件，所有响应都带 sim 标记。"""

import itertools
import threading
import time

from app.device_gateway.envelope import now_text


class DemoSimulator:
    """演示设备的模拟实现：记下每次测量与运行，按参数返回可预期的结果。"""

    def __init__(self) -> None:
        """初始化模拟后端。"""
        self._lock = threading.Lock()
        self._counter = itertools.count(1)
        self._started_at: dict[str, str] = {}

    def measure(self, sample: str, scans: int) -> dict:
        """模拟一次瞬时测量，立即返回。

        Args:
            sample: 样品名称。
            scans: 扫描次数。

        Returns:
            测量结果，含本次序号与一个固定的测量值。
        """
        with self._lock:
            serial = next(self._counter)
        return {
            "sample": sample,
            "scans": scans,
            "serial": serial,
            "value": 42.5,
            "unit": "mg/L",
            "measured_at": now_text(),
            "sim": True,
        }

    def begin_run(self, task_id: str) -> dict:
        """记下一次耗时任务的开始时间。

        Args:
            task_id: 任务 ID。

        Returns:
            开始时的信息。
        """
        with self._lock:
            self._started_at[task_id] = now_text()
        return {"task_id": task_id, "started_at": self._started_at[task_id]}

    def finish_run(self, task_id: str, seconds: float, steps: int) -> dict:
        """汇总一次耗时任务的运行结果。

        Args:
            task_id: 任务 ID。
            seconds: 实际运行秒数。
            steps: 一共分了几步上报进度。

        Returns:
            运行结果。
        """
        with self._lock:
            started_at = self._started_at.pop(task_id, None)
        return {
            "task_id": task_id,
            "started_at": started_at,
            "seconds": round(seconds, 3),
            "steps": steps,
            "done": True,
            "sim": True,
        }

    def build_report(self, task_id: str, sample: str) -> dict:
        """模拟生成报告文件。

        Args:
            task_id: 任务 ID，用来命名文件。
            sample: 报告标题里的样品名。

        Returns:
            文件数量与文件名。
        """
        time.sleep(0.2)
        return {
            "task_id": task_id,
            "files": [
                f"{task_id}-result.csv",
                f"{task_id}-report.txt",
            ],
            "sample": sample,
            "sim": True,
        }

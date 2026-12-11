"""示例设备的模拟后端，不连任何硬件。"""

import itertools
import threading


class DemoSimulator:
    """示例设备的模拟实现。"""

    def __init__(self) -> None:
        """初始化模拟后端。"""
        self._lock = threading.Lock()
        self._counter = itertools.count(1)

    def measure(self, sample: str, scans: int) -> dict:
        """模拟一次测量。

        Args:
            sample: 样品名称。
            scans: 扫描次数。

        Returns:
            测量结果。
        """
        with self._lock:
            serial = next(self._counter)
        return {"sample": sample, "scans": scans, "serial": serial, "value": 42.5}

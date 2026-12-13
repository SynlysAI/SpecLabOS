"""Raman 设备的模拟实现，对外方法与 RamanClient 一致。"""

import threading

from app.device_gateway.envelope import now_text


class RamanSimulator:
    """Raman 的模拟后端：不连硬件，三个任务都返回成功。"""

    def __init__(self) -> None:
        """初始化模拟后端。"""
        self._lock = threading.Lock()
        self._captures: dict[str, dict] = {}

    def probe(self) -> None:
        """模拟设备总是可达。"""

    def capture(self, req_id: str, capture: dict) -> dict:
        """记下这次采集，返回受理成功。

        Args:
            req_id: 请求编号。
            capture: 采集任务参数。

        Returns:
            模拟的厂商响应。
        """
        with self._lock:
            self._captures[req_id] = dict(capture or {})
        return {"code": 0, "msg": "success", "data": {"req_id": req_id, "accepted": True, "sim": True}}

    def camera_focus(self, rt, rb, s) -> dict:
        """返回对焦成功。

        Args:
            rt: 上限。
            rb: 下限。
            s: 步长。

        Returns:
            模拟的厂商响应。
        """
        return {
            "code": 0,
            "msg": "success",
            "data": {"focused": True, "rt": rt, "rb": rb, "s": s, "sim": True},
        }

    def get_result(self, req_id: str) -> dict:
        """按请求编号返回采集状态。

        Args:
            req_id: 请求编号。

        Returns:
            模拟的厂商响应。
        """
        with self._lock:
            known = req_id in self._captures
        return {
            "code": 0,
            "msg": "success",
            "data": {
                "req_id": req_id,
                "status": "finished" if known else "not_found",
                "finished_at": now_text(),
                "sim": True,
            },
        }

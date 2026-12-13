"""NMR 厂商接口客户端，调用方式与迁移前平台内置模块一致。"""

import socket
from typing import Any
from urllib.parse import urlsplit

import requests

from app.device_gateway.errors import DeviceError, DeviceUnreachable

CONNECT_TIMEOUT_SECONDS = 1.0


class NMRClient:
    """NMR 厂商 HTTP 接口客户端。"""

    def __init__(self, base_url: str, timeout_seconds: float = 30.0) -> None:
        """初始化客户端。

        Args:
            base_url: NMR 服务基础地址。
            timeout_seconds: 单次请求超时时间（秒）。
        """
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds

    @staticmethod
    def _port_open(url: str, timeout: float) -> bool:
        """探测地址的 TCP 端口是否可达。

        Args:
            url: 服务基础地址。
            timeout: 超时时间（秒）。

        Returns:
            端口可达时返回 True。

        Raises:
            DeviceUnreachable: 地址不合法。
        """
        try:
            parts = urlsplit(url if "//" in url else f"//{url}", scheme="http")
            host = parts.hostname or "127.0.0.1"
            port = parts.port or (443 if parts.scheme == "https" else 80)
        except ValueError as exc:
            raise DeviceUnreachable(f"接口地址不合法：{url}") from exc
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            return False

    def probe(self) -> None:
        """探测服务端口可达性，与迁移前平台的 TCP 探活口径一致。

        Raises:
            DeviceUnreachable: 端口不可达。
        """
        if not self._base_url or not self._port_open(
            self._base_url, CONNECT_TIMEOUT_SECONDS
        ):
            raise DeviceUnreachable(f"设备接口不可达：{self._base_url}")

    def upload_task_info(self, task_info: list[Any]) -> dict:
        """下发核磁检测参数。

        Args:
            task_info: 核磁任务参数列表。

        Returns:
            厂商接口响应。
        """
        return self._request("POST", "/task/info", json_body={"task_info": task_info})

    def start_task(self, batch_id: Any) -> dict:
        """启动指定批次的核磁任务。

        Args:
            batch_id: 核磁批次编号。

        Returns:
            厂商接口响应。
        """
        return self._request("POST", "/task/start", json_body={"batch_id": batch_id})

    def get_task_status(self, batch_id: Any) -> dict:
        """查询指定批次的核磁任务状态。

        Args:
            batch_id: 核磁批次编号。

        Returns:
            厂商接口响应。
        """
        return self._request("GET", "/task/status", params={"batch_id": batch_id})

    def list_templates(self) -> dict:
        """查询 NMR 模板列表。

        Returns:
            厂商接口响应。
        """
        return self._request("GET", "/check")

    def change_params(self, stamp: Any, params: list[Any]) -> dict:
        """修改 NMR 运行参数。

        Args:
            stamp: 参数时间戳或批次标识。
            params: 参数名与参数值列表。

        Returns:
            厂商接口响应。
        """
        return self._request(
            "POST",
            "/param/change",
            json_body={"stamp": stamp, "params": params},
        )

    def agv_interact(self, payload: dict[str, Any] | None = None) -> dict:
        """执行 NMR AGV 上下料交互。

        Args:
            payload: AGV 请求参数。

        Returns:
            厂商接口响应。
        """
        return self._request("POST", "/agv", json_body=payload or {})

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: Any | None = None,
    ) -> dict:
        """调用一次厂商 HTTP 接口。

        Args:
            method: HTTP 方法。
            path: 接口路径。
            params: 查询参数。
            json_body: JSON 请求体。

        Returns:
            响应字典；响应不是 JSON 对象时包成标准字典。

        Raises:
            DeviceUnreachable: 连不上或超时。
            DeviceError: 厂商接口返回 HTTP 错误。
        """
        url = f"{self._base_url}{path}"
        try:
            response = requests.request(
                method=method,
                url=url,
                params=params,
                json=json_body,
                timeout=self._timeout_seconds,
            )
        except requests.exceptions.Timeout as exc:
            raise DeviceUnreachable(f"设备接口响应超时：{url}") from exc
        except requests.exceptions.RequestException as exc:
            raise DeviceUnreachable(f"设备接口不可达：{url}") from exc
        if response.status_code >= 400:
            raise DeviceError(f"设备接口返回错误：HTTP {response.status_code}（{path}）")
        try:
            data = response.json()
        except ValueError:
            return {"raw_text": response.text}
        if isinstance(data, dict):
            return data
        return {"data": data}

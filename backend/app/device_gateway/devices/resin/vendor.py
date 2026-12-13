"""Resin 厂商接口客户端，调用方式与迁移前平台内置模块一致。"""

import socket
from typing import Any
from urllib.parse import urlsplit

import requests

from app.device_gateway.errors import DeviceError, DeviceUnreachable

CONNECT_TIMEOUT_SECONDS = 1.0


class ResinClient:
    """Resin 厂商 HTTP 接口客户端。"""

    def __init__(self, base_url: str, timeout_seconds: float = 30.0) -> None:
        """初始化客户端。

        Args:
            base_url: Resin 服务基础地址。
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

    def health_check(self) -> dict:
        """检查 Resin 工作站健康状态。

        Returns:
            厂商接口响应。
        """
        return self._request("GET", "/health")

    def trigger_generate(
        self,
        experiment_plan: str,
        request_id: str | None = None,
    ) -> dict:
        """触发 Resin 解析实验方案。

        Args:
            experiment_plan: 实验方案文本。
            request_id: 可选请求标识。

        Returns:
            厂商接口响应。
        """
        payload: dict[str, Any] = {"experiment_plan": experiment_plan}
        if request_id:
            payload["request_id"] = request_id
        return self._request("POST", "/api/v1/experiment/trigger", json_body=payload)

    def execute_process(self, request_id: str | None = None) -> dict:
        """执行 Resin 工艺流程。

        Args:
            request_id: 可选请求标识。

        Returns:
            厂商接口响应。
        """
        payload = {"request_id": request_id} if request_id else None
        return self._request("POST", "/api/v1/experiment/execute", json_body=payload)

    def get_experiment_status(self) -> dict:
        """查询 Resin 流程执行状态。

        Returns:
            厂商接口响应。
        """
        return self._request("GET", "/api/v1/experiment/status")

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
    ) -> dict:
        """调用一次厂商 HTTP 接口。

        Args:
            method: HTTP 方法。
            path: 接口路径。
            json_body: JSON 请求体。

        Returns:
            响应字典。

        Raises:
            DeviceUnreachable: 连不上或超时。
            DeviceError: 厂商接口返回 HTTP 错误。
        """
        url = f"{self._base_url}{path}"
        try:
            response = requests.request(
                method=method,
                url=url,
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
        return data if isinstance(data, dict) else {"data": data}

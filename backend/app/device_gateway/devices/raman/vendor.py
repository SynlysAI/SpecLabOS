"""Raman 厂商接口客户端，调用方式与迁移前平台内置模块里的一致。"""

import socket
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import urlsplit

import requests

from app.device_gateway.errors import DeviceError, DeviceUnreachable

CONNECT_TIMEOUT_SECONDS = 0.5
CAPTURE_PATH = "/raman/jy/capture"
CAMERA_PATH = "/raman/jy/camera"
RESULT_PATH = "/raman/jy/result"


class RamanClient:
    """Raman 厂商 HTTP 接口的客户端。"""

    def __init__(
        self,
        capture_base_url: str,
        result_base_url: str,
        timeout_seconds: float = 60.0,
    ) -> None:
        """初始化客户端。

        Args:
            capture_base_url: 采集与对焦接口的基础地址。
            result_base_url: 结果查询接口的基础地址。
            timeout_seconds: 单次调用的超时时间（秒）。
        """
        self._capture_base_url = capture_base_url.rstrip("/")
        self._result_base_url = result_base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds

    def capture(self, req_id: str, capture: Any) -> dict:
        """下发采集任务。

        Args:
            req_id: 请求编号。
            capture: 采集任务的 body 参数。

        Returns:
            厂商的 JSON 响应。
        """
        return self._request(
            "POST",
            f"{self._capture_base_url}{CAPTURE_PATH}",
            json_body={"req_id": req_id, "capture": capture},
            timeout=self._timeout_seconds,
        )

    def camera_focus(self, rt: Any, rb: Any, s: Any) -> dict:
        """执行镜头自动对焦。

        Args:
            rt: 上限。
            rb: 下限。
            s: 步长。

        Returns:
            厂商的 JSON 响应。
        """
        return self._request(
            "POST",
            f"{self._capture_base_url}{CAMERA_PATH}",
            json_body={"rt": rt, "rb": rb, "s": s, "method": 0},
            timeout=self._timeout_seconds,
        )

    def get_result(self, req_id: str) -> dict:
        """查询一次采集的状态或结果。

        Args:
            req_id: 请求编号。

        Returns:
            厂商的 JSON 响应。
        """
        return self._request(
            "GET",
            f"{self._result_base_url}{RESULT_PATH}",
            params={"req_id": req_id},
            timeout=self._timeout_seconds,
        )

    def probe(self) -> None:
        """对采集与结果两个地址做端口可达性探测，并行进行，总时长不超过 1 秒。

        任一可达即认为设备在线，与迁移前平台的探活口径一致。

        Raises:
            DeviceUnreachable: 两个地址都不可达。
        """
        urls = [url for url in (self._capture_base_url, self._result_base_url) if url]
        if not urls:
            raise DeviceUnreachable("设备接口不可达：未配置接口地址")
        with ThreadPoolExecutor(max_workers=len(urls)) as pool:
            reachable = list(
                pool.map(lambda url: self._port_open(url, CONNECT_TIMEOUT_SECONDS), urls)
            )
        if not any(reachable):
            raise DeviceUnreachable(f"设备接口不可达：{', '.join(urls)}")

    @staticmethod
    def _port_open(url: str, timeout: float) -> bool:
        """探测一个地址的端口是否可达。

        Args:
            url: 形如 http://主机:端口 或 主机:端口 的地址。
            timeout: 超时时间（秒）。

        Returns:
            可达时为 True。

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

    @staticmethod
    def _request(
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        timeout: float,
    ) -> dict:
        """调一次厂商接口。

        Args:
            method: HTTP 方法。
            url: 完整地址。
            params: 查询参数。
            json_body: 请求体。
            timeout: 超时时间（秒）。

        Returns:
            厂商的 JSON 响应；响应不是 JSON 对象时是 {"raw_text": 响应文本}。

        Raises:
            DeviceUnreachable: 连不上或超时。
            DeviceError: 厂商接口返回 HTTP 错误。
        """
        try:
            response = requests.request(
                method=method,
                url=url,
                json=json_body,
                params=params,
                timeout=timeout,
            )
        except requests.exceptions.Timeout as exc:
            raise DeviceUnreachable(f"设备接口响应超时：{url}") from exc
        except requests.exceptions.RequestException as exc:
            raise DeviceUnreachable(f"设备接口不可达：{url}") from exc
        if response.status_code >= 400:
            path = urlsplit(url).path
            raise DeviceError(f"设备接口返回错误：HTTP {response.status_code}（{path}）")
        try:
            data = response.json()
        except ValueError:
            data = None
        return data if isinstance(data, dict) else {"raw_text": response.text}

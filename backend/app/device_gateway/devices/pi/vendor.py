"""PI 厂商接口客户端，调用方式与迁移前平台内置模块一致。"""

from typing import Any

import requests

from app.device_gateway.errors import DeviceError, DeviceUnreachable

HEALTH_TIMEOUT_SECONDS = 2.0


class PIClient:
    """PI 厂商 HTTP 接口客户端。"""

    def __init__(
        self,
        base_url: str,
        timeout_seconds: float = 30.0,
        status_timeout_seconds: float | None = None,
    ) -> None:
        """初始化客户端。

        Args:
            base_url: PI 服务基础地址。
            timeout_seconds: 任务调用超时时间（秒）。
            status_timeout_seconds: 健康检查超时时间（秒）。
        """
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._status_timeout_seconds = status_timeout_seconds or HEALTH_TIMEOUT_SECONDS

    def probe(self) -> dict:
        """调用健康检查接口探测在线状态。

        Returns:
            健康检查响应字典。
        """
        return self._request(
            "GET",
            "/health",
            timeout=self._status_timeout_seconds,
            treat_5xx_as_unreachable=True,
        )

    def health_check(self) -> dict:
        """执行 PI 健康检查。

        Returns:
            健康检查响应。
        """
        return self._request("GET", "/health", timeout=self._timeout_seconds)

    def power_on(self) -> dict:
        """触发 PI 启动按钮。

        Returns:
            厂商接口响应。
        """
        return self._request("POST", "/ui/start", timeout=self._timeout_seconds)

    def pause(self) -> dict:
        """触发 PI 暂停按钮。

        Returns:
            厂商接口响应。
        """
        return self._request("POST", "/ui/pause", timeout=self._timeout_seconds)

    def power_off(self) -> dict:
        """触发 PI 停止按钮。

        Returns:
            厂商接口响应。
        """
        return self._request("POST", "/ui/stop", timeout=self._timeout_seconds)

    def _request(
        self,
        method: str,
        path: str,
        *,
        timeout: float,
        treat_5xx_as_unreachable: bool = False,
    ) -> dict:
        """调用一次厂商 HTTP 接口。

        Args:
            method: HTTP 方法。
            path: 接口路径。
            timeout: 超时时间（秒）。
            treat_5xx_as_unreachable: 探活时 5xx 视为服务不可达。

        Returns:
            响应字典。

        Raises:
            DeviceUnreachable: 连不上、超时，或探活遇到 5xx。
            DeviceError: 厂商接口返回 HTTP 错误或非 JSON 响应。
        """
        url = f"{self._base_url}{path}"
        try:
            response = requests.request(method=method, url=url, timeout=timeout)
        except requests.exceptions.Timeout as exc:
            raise DeviceUnreachable(f"设备接口响应超时：{url}") from exc
        except requests.exceptions.RequestException as exc:
            raise DeviceUnreachable(f"设备接口不可达：{url}") from exc
        if response.status_code >= 500 and treat_5xx_as_unreachable:
            raise DeviceUnreachable(f"设备状态服务不可用：HTTP {response.status_code}（{path}）")
        if response.status_code >= 400:
            raise DeviceError(f"设备接口返回错误：HTTP {response.status_code}（{path}）")
        try:
            data: Any = response.json()
        except ValueError:
            return {"raw_text": response.text}
        return data if isinstance(data, dict) else {"data": data}

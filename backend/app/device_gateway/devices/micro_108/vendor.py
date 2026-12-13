"""micro_108 厂商接口客户端，调用方式与迁移前 Station 工位模块一致。"""

from typing import Any

import requests

from app.device_gateway.errors import DeviceError, DeviceUnreachable

ACTION_KEY = "micro"
HEALTH_TIMEOUT_SECONDS = 2.0


class MicroCharacterizationClient:
    """微观表征设备 HTTP 接口客户端。"""

    def __init__(
        self,
        base_url: str,
        timeout_seconds: float = 30.0,
        status_timeout_seconds: float | None = None,
    ) -> None:
        """初始化客户端。

        Args:
            base_url: Station 服务基础地址。
            timeout_seconds: 任务请求超时时间（秒）。
            status_timeout_seconds: 健康检查超时时间（秒）。
        """
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._status_timeout_seconds = status_timeout_seconds or HEALTH_TIMEOUT_SECONDS

    def health_check(self) -> dict:
        """调用 Station 健康检查接口并校验 micro 工位是否已加载。

        Returns:
            包含 loaded 标志与原始响应的字典。
        """
        result = self._request(
            "GET",
            "/health",
            timeout=self._status_timeout_seconds,
            treat_5xx_as_unreachable=True,
        )
        loaded_devices = result.get("devices_loaded") or []
        return {"loaded": ACTION_KEY in loaded_devices, "raw": result}

    def check_status(self) -> dict:
        """查询微观表征设备状态。

        Returns:
            厂商接口响应。
        """
        return self._request("POST", f"/{ACTION_KEY}/status", timeout=self._timeout_seconds)

    def power_on(self) -> dict:
        """启动微观表征设备。

        Returns:
            厂商接口响应。
        """
        return self._request(
            "POST",
            f"/{ACTION_KEY}/action",
            json_body={"action": "启动"},
            timeout=self._timeout_seconds,
        )

    def power_off(self) -> dict:
        """停止微观表征设备。

        Returns:
            厂商接口响应。
        """
        return self._request(
            "POST",
            f"/{ACTION_KEY}/action",
            json_body={"action": "停止"},
            timeout=self._timeout_seconds,
        )

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        timeout: float,
        treat_5xx_as_unreachable: bool = False,
    ) -> dict:
        """调用一次厂商 HTTP 接口。

        Args:
            method: HTTP 方法。
            path: 接口路径。
            json_body: JSON 请求体。
            timeout: 超时时间（秒）。
            treat_5xx_as_unreachable: 探活时 5xx 视为服务不可达。

        Returns:
            响应字典。

        Raises:
            DeviceUnreachable: 连不上、超时，或探活遇到 5xx。
            DeviceError: 厂商接口返回 HTTP 错误。
        """
        url = f"{self._base_url}{path}"
        try:
            response = requests.request(
                method=method,
                url=url,
                json=json_body,
                timeout=timeout,
            )
        except requests.exceptions.Timeout as exc:
            raise DeviceUnreachable(f"设备接口响应超时：{url}") from exc
        except requests.exceptions.RequestException as exc:
            raise DeviceUnreachable(f"设备接口不可达：{url}") from exc
        if response.status_code >= 500 and treat_5xx_as_unreachable:
            raise DeviceUnreachable(f"设备状态服务不可用：HTTP {response.status_code}（{path}）")
        if response.status_code >= 400:
            raise DeviceError(f"设备接口返回错误：HTTP {response.status_code}（{path}）")
        try:
            data = response.json()
        except ValueError:
            return {"raw_text": response.text}
        return data if isinstance(data, dict) else {"data": data}

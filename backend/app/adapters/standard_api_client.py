"""SLS-PR-01 标准设备接口客户端。"""

from dataclasses import dataclass, replace
from typing import Any, Callable

import requests

API_PREFIX = "/api/v1"

BUSINESS_CODE_MESSAGES: dict[int, str] = {
    40001: "参数校验失败",
    40101: "设备认证失败",
    40301: "无权限调用设备接口",
    40401: "设备侧资源不存在",
    40901: "设备任务状态冲突",
    41001: "设备不支持该能力",
    41002: "设备忙",
    42001: "设备硬件或工艺异常",
    50001: "设备内部错误",
}


class StandardApiError(Exception):
    """标准设备调用失败。"""

    def __init__(
        self,
        message: str,
        *,
        code: int = 0,
        http_status: int = 0,
    ) -> None:
        """初始化调用错误。

        Args:
            message: 面向用户的中文说明。
            code: 设备返回的业务码；网络错误或非业务错误时为 0。
            http_status: 设备返回的 HTTP 状态码；没有响应时为 0。
        """
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status


@dataclass(frozen=True)
class StandardApiConfig:
    """单台标准设备的连接配置。"""

    base_url: str
    token: str = ""
    auth_type: str = "bearer"
    timeout_seconds: float = 30.0


Requester = Callable[..., Any]


class StandardApiClient:
    """SLS-PR-01 标准设备接口客户端。

    只负责拼地址、带认证、拆统一包络，不关心业务语义。
    """

    def __init__(
        self,
        config: StandardApiConfig,
        requester: Requester = requests.request,
    ) -> None:
        """初始化客户端。

        Args:
            config: 连接配置。
            requester: 发起 HTTP 请求的函数，签名同 requests.request；测试时可替换。
        """
        self._config = config
        self._requester = requester

    @property
    def config(self) -> StandardApiConfig:
        """连接配置。"""
        return self._config

    def with_timeout(self, timeout_seconds: float) -> "StandardApiClient":
        """返回一个只改了超时时间的新客户端。

        Args:
            timeout_seconds: 单次调用的超时时间（秒）。

        Returns:
            超时时间不同的新客户端。
        """
        return StandardApiClient(
            replace(self._config, timeout_seconds=timeout_seconds),
            self._requester,
        )

    def get_device_info(self) -> dict:
        """读取设备信息，对应 GET /device/info。"""
        return self.request("GET", "/device/info")

    def get_device_status(self) -> dict:
        """读取设备状态，对应 GET /device/status。"""
        return self.request("GET", "/device/status")

    def create_task(self, payload: dict) -> dict:
        """下发任务，对应 POST /tasks。"""
        return self.request("POST", "/tasks", json_body=payload)

    def get_task(self, task_id: str) -> dict:
        """查询任务，对应 GET /tasks/{task_id}。"""
        return self.request("GET", f"/tasks/{task_id}")

    def task_action(self, action: str, task_id: str) -> dict:
        """控制任务，对应 POST /tasks/{task_id}/{action}。"""
        return self.request("POST", f"/tasks/{task_id}/{action}", json_body={})

    def get_task_results(self, task_id: str) -> dict:
        """读取任务结果，对应 GET /tasks/{task_id}/results。"""
        return self.request("GET", f"/tasks/{task_id}/results")

    def get_task_files(self, task_id: str) -> dict:
        """读取任务文件清单，对应 GET /tasks/{task_id}/files。"""
        return self.request("GET", f"/tasks/{task_id}/files")

    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict | None = None,
    ) -> dict:
        """调用设备接口并返回统一包络里的 data。

        Args:
            method: HTTP 方法。
            path: 相对基础路径的接口路径，如 /tasks。
            json_body: 请求体；没有请求体时为 None。

        Returns:
            包络里的 data；设备没有返回 data 时为空字典。

        Raises:
            StandardApiError: 网络异常、认证失败、HTTP 错误或业务码非 0。
        """
        url = self._build_url(self._config.base_url, path)
        try:
            response = self._requester(
                method=method,
                url=url,
                json=json_body,
                headers=self._build_headers(),
                timeout=self._config.timeout_seconds,
            )
        except requests.exceptions.Timeout as exc:
            raise StandardApiError(f"设备响应超时：{path}") from exc
        except requests.exceptions.ConnectionError as exc:
            raise StandardApiError(f"设备连接失败：{path}") from exc
        except requests.exceptions.RequestException as exc:
            raise StandardApiError(f"设备请求失败：{exc}") from exc
        return self._unwrap(response, path)

    @staticmethod
    def _build_url(base_url: str, path: str) -> str:
        """拼出完整的接口地址。

        基础地址带不带 /api/v1 都可以，带了的不会重复拼接。

        Args:
            base_url: 设备侧服务的基础地址。
            path: 相对基础路径的接口路径。

        Returns:
            完整地址。
        """
        root = str(base_url or "").rstrip("/")
        if not root.endswith(API_PREFIX):
            root = f"{root}{API_PREFIX}"
        return f"{root}/{str(path).lstrip('/')}"

    def _build_headers(self) -> dict:
        """构造请求头，按认证方式带上令牌。"""
        headers = {"Accept": "application/json"}
        if self._config.token:
            if self._config.auth_type == "api_key":
                headers["X-API-Key"] = self._config.token
            else:
                headers["Authorization"] = f"Bearer {self._config.token}"
        return headers

    @staticmethod
    def _unwrap(response: Any, path: str) -> dict:
        """拆统一包络。

        Args:
            response: HTTP 响应。
            path: 本次调用的接口路径，用于错误说明。

        Returns:
            包络里的 data。

        Raises:
            StandardApiError: 认证失败、HTTP 错误或业务码非 0。
        """
        http_status = int(getattr(response, "status_code", 0) or 0)
        if http_status in (401, 403):
            raise StandardApiError(
                "设备认证失败或无权限，请检查设备令牌",
                code=40101,
                http_status=http_status,
            )
        try:
            body = response.json()
        except ValueError as exc:
            raise StandardApiError(
                f"设备响应不是 JSON（HTTP {http_status}）：{path}",
                http_status=http_status,
            ) from exc
        if not isinstance(body, dict):
            raise StandardApiError(
                f"设备响应格式不正确：{path}",
                http_status=http_status,
            )
        try:
            code = int(body.get("code") or 0)
        except (TypeError, ValueError) as exc:
            raise StandardApiError(
                f"设备响应格式不正确：{path}",
                http_status=http_status,
            ) from exc
        message = str(body.get("message") or "").strip()
        if code != 0:
            label = BUSINESS_CODE_MESSAGES.get(code, "设备返回错误")
            raise StandardApiError(
                f"{label}：{message}" if message else label,
                code=code,
                http_status=http_status,
            )
        if http_status >= 400:
            raise StandardApiError(
                f"设备接口 HTTP 错误 {http_status}：{path}",
                http_status=http_status,
            )
        data = body.get("data")
        return dict(data) if isinstance(data, dict) else {}

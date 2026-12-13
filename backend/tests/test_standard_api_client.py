"""SLS-PR-01 标准设备接口客户端测试。"""

import pytest
import requests

from app.adapters.standard_api_client import (
    StandardApiClient,
    StandardApiConfig,
    StandardApiError,
)


class FakeResponse:
    """内存版 HTTP 响应。"""

    def __init__(self, payload: dict | None = None, status_code: int = 200) -> None:
        """初始化响应；payload 为 None 表示响应体不是 JSON。"""
        self._payload = payload
        self.status_code = status_code

    def json(self) -> dict:
        """返回预设的响应体。"""
        if self._payload is None:
            raise ValueError("响应不是 JSON")
        return self._payload


class RecordingRequester:
    """记录调用参数并返回预设响应的请求函数。"""

    def __init__(
        self,
        response: FakeResponse | None = None,
        error: Exception | None = None,
    ) -> None:
        """初始化请求函数。

        Args:
            response: 预设响应。
            error: 预设异常，不为 None 时调用即抛出。
        """
        self.calls: list[dict] = []
        self._response = response or FakeResponse(
            {"code": 0, "message": "ok", "data": {}}
        )
        self._error = error

    def __call__(self, **kwargs) -> FakeResponse:
        """记录参数后返回预设响应。"""
        self.calls.append(kwargs)
        if self._error is not None:
            raise self._error
        return self._response


def _client(requester: RecordingRequester, **config) -> StandardApiClient:
    """构造指向假地址的客户端。"""
    return StandardApiClient(
        StandardApiConfig(base_url="http://device.local", **config),
        requester=requester,
    )


def test_request_unwraps_data_and_sends_bearer_token() -> None:
    """拆出包络里的 data，并带上 Bearer 令牌。"""
    requester = RecordingRequester(
        FakeResponse({"code": 0, "message": "ok", "data": {"device_id": "d-1"}})
    )
    client = _client(requester, token="t-1")

    data = client.get_device_info()

    assert data == {"device_id": "d-1"}
    call = requester.calls[0]
    assert call["method"] == "GET"
    assert call["url"] == "http://device.local/api/v1/device/info"
    assert call["headers"]["Authorization"] == "Bearer t-1"
    assert call["timeout"] == 30.0


def test_api_key_auth_uses_header_and_keeps_existing_prefix() -> None:
    """API Key 走请求头；地址里已经有 /api/v1 时不重复拼接。"""
    requester = RecordingRequester()
    client = StandardApiClient(
        StandardApiConfig(
            base_url="http://device.local/api/v1/",
            token="k-1",
            auth_type="api_key",
        ),
        requester=requester,
    )

    client.get_device_status()

    call = requester.calls[0]
    assert call["url"] == "http://device.local/api/v1/device/status"
    assert call["headers"]["X-API-Key"] == "k-1"
    assert "Authorization" not in call["headers"]


def test_business_error_is_translated() -> None:
    """业务码非 0 时转成中文说明，并保留业务码。"""
    requester = RecordingRequester(
        FakeResponse(
            {"code": 41002, "message": "设备正在执行其他任务", "data": None},
            status_code=409,
        )
    )
    client = _client(requester)

    with pytest.raises(StandardApiError) as exc_info:
        client.create_task({"task_type": "t"})

    assert exc_info.value.code == 41002
    assert exc_info.value.message == "设备忙：设备正在执行其他任务"


def test_unknown_business_code_keeps_device_message() -> None:
    """表外的业务码原样保留设备返回的说明。"""
    requester = RecordingRequester(
        FakeResponse({"code": 50999, "message": "自定义错误", "data": None})
    )
    client = _client(requester)

    with pytest.raises(StandardApiError) as exc_info:
        client.get_task("T-1")

    assert exc_info.value.code == 50999
    assert exc_info.value.message == "设备返回错误：自定义错误"


def test_non_numeric_business_code_is_reported_as_standard_error() -> None:
    """包络里的业务码不是数字时按响应格式不正确处理，不漏出 ValueError。"""
    requester = RecordingRequester(
        FakeResponse({"code": "E-1", "message": "boom", "data": None})
    )
    client = _client(requester)

    with pytest.raises(StandardApiError) as exc_info:
        client.get_device_info()

    assert "格式不正确" in exc_info.value.message


@pytest.mark.parametrize(
    "error, fragment",
    [
        (requests.exceptions.Timeout("slow"), "设备响应超时"),
        (requests.exceptions.ConnectionError("down"), "设备连接失败"),
    ],
)
def test_network_errors_are_classified(error: Exception, fragment: str) -> None:
    """超时与连接失败分别给出可读的原因。"""
    client = _client(RecordingRequester(error=error))

    with pytest.raises(StandardApiError) as exc_info:
        client.get_task("T-1")

    assert fragment in exc_info.value.message


def test_auth_failure_is_reported_even_when_body_is_not_json() -> None:
    """HTTP 401 且响应体不是 JSON 时，仍然报认证失败。"""
    client = _client(RecordingRequester(FakeResponse(None, status_code=401)))

    with pytest.raises(StandardApiError) as exc_info:
        client.get_device_info()

    assert exc_info.value.code == 40101


def test_http_error_without_business_code_is_reported() -> None:
    """HTTP 500 且业务码为 0 时，按 HTTP 错误报告。"""
    requester = RecordingRequester(
        FakeResponse({"code": 0, "message": "ok", "data": {}}, status_code=500)
    )
    client = _client(requester)

    with pytest.raises(StandardApiError) as exc_info:
        client.get_device_info()

    assert exc_info.value.http_status == 500


def test_missing_data_returns_empty_dict() -> None:
    """设备没有返回 data 时返回空字典。"""
    client = _client(RecordingRequester(FakeResponse({"code": 0, "message": "ok"})))

    assert client.get_task_files("T-1") == {}


def test_with_timeout_returns_client_with_new_timeout() -> None:
    """with_timeout 只改超时，其余配置不变。"""
    requester = RecordingRequester()
    client = _client(requester, token="t-1")

    client.with_timeout(5).get_device_status()

    assert requester.calls[0]["timeout"] == 5
    assert requester.calls[0]["headers"]["Authorization"] == "Bearer t-1"


def test_task_action_posts_to_action_path() -> None:
    """任务控制拼出 /tasks/{id}/{action}。"""
    requester = RecordingRequester()
    client = _client(requester)

    client.task_action("stop", "T-1")

    call = requester.calls[0]
    assert call["method"] == "POST"
    assert call["url"] == "http://device.local/api/v1/tasks/T-1/stop"
    assert call["json"] == {}

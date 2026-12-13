"""统一包络与业务错误码测试。"""

import pytest

from app.device_gateway.envelope import HTTP_STATUS_BY_CODE, ApiError, error_body, ok


def test_ok_wraps_data() -> None:
    """成功包络带上业务码 0、数据与时间。"""
    body = ok({"a": 1})

    assert body["code"] == 0
    assert body["message"] == "ok"
    assert body["data"] == {"a": 1}
    assert body["timestamp"]


def test_error_body_keeps_message() -> None:
    """失败包络保留传入的中文说明。"""
    body = error_body(40901, "状态冲突：任务已是终态 COMPLETED")

    assert body == {
        "code": 40901,
        "message": "状态冲突：任务已是终态 COMPLETED",
        "data": None,
        "timestamp": body["timestamp"],
    }


def test_error_body_falls_back_to_default_message() -> None:
    """没给说明时用业务码对应的默认中文说明。"""
    assert error_body(41002)["message"] == "设备忙"
    assert error_body(50999)["message"] == "设备返回错误"


@pytest.mark.parametrize(
    "code, http_status",
    [
        (40001, 400),
        (40101, 401),
        (40301, 403),
        (40401, 404),
        (40901, 409),
        (41001, 405),
        (41002, 409),
        (42001, 422),
        (50001, 500),
    ],
)
def test_business_code_maps_to_http_status(code: int, http_status: int) -> None:
    """每个标准业务码都对应标准 2.4 节规定的 HTTP 状态码。"""
    assert HTTP_STATUS_BY_CODE[code] == http_status


def test_api_error_carries_code() -> None:
    """接口错误带着业务码与中文说明。"""
    error = ApiError("设备正在执行任务 T-1", code=41002)

    assert error.code == 41002
    assert error.message == "设备正在执行任务 T-1"

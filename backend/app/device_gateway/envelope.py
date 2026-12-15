"""统一包络与业务错误码，取值见 SLS-PR-01 第 2.3、2.4 节。"""

from datetime import datetime, timezone
from typing import Any

HTTP_STATUS_BY_CODE: dict[int, int] = {
    40001: 400,
    40101: 401,
    40301: 403,
    40401: 404,
    40901: 409,
    41001: 405,
    41002: 409,
    42001: 422,
    50001: 500,
}

DEFAULT_ERROR_MESSAGE: dict[int, str] = {
    40001: "参数校验失败",
    40101: "设备认证失败",
    40301: "无权限调用设备接口",
    40401: "资源不存在",
    40901: "状态冲突",
    41001: "设备不支持该能力",
    41002: "设备忙",
    42001: "设备硬件或工艺异常",
    50001: "设备内部错误",
}


class ApiError(Exception):
    """按业务码返回的错误，由应用统一转成带 HTTP 状态码的包络。"""

    def __init__(self, message: str, *, code: int = 50001) -> None:
        """初始化接口错误。

        Args:
            message: 面向用户的中文说明。
            code: 标准业务码。
        """
        super().__init__(message)
        self.message = message
        self.code = code


def now_text() -> str:
    """返回当前带时区的 ISO 8601 时间。"""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ok(data: Any = None) -> dict:
    """包一层成功包络。

    Args:
        data: 放在包络 data 里的数据。

    Returns:
        标准成功包络。
    """
    return {"code": 0, "message": "ok", "data": data, "timestamp": now_text()}


def error_body(code: int, message: str = "") -> dict:
    """包一层失败包络。

    Args:
        code: 标准业务码。
        message: 中文说明；为空时取业务码对应的默认说明。

    Returns:
        标准失败包络。
    """
    return {
        "code": code,
        "message": message or DEFAULT_ERROR_MESSAGE.get(code, "设备返回错误"),
        "data": None,
        "timestamp": now_text(),
    }

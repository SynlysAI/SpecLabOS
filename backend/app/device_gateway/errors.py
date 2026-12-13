"""设备包与网关之间约定的异常。"""


class DeviceError(Exception):
    """设备侧业务错误，对应业务码 42001。"""

    def __init__(self, message: str, *, code: str = "E-DEVICE-01") -> None:
        """初始化设备业务错误。

        Args:
            message: 中文说明。
            code: 设备侧错误码。
        """
        super().__init__(message)
        self.message = message
        self.code = code


class DeviceUnreachable(Exception):
    """设备接口不可达或超时，对应业务码 50001。"""

    def __init__(self, message: str) -> None:
        """初始化不可达错误。

        Args:
            message: 中文说明。
        """
        super().__init__(message)
        self.message = message


class TaskCanceled(Exception):
    """任务收到停止请求。"""

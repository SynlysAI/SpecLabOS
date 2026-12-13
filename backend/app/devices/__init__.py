"""设备模块。"""


def load_builtin_devices() -> None:
    """加载设备扩展集成与内置设备网关，触发注册。

    原有 API 接入设备均已迁入 backend/app/device_gateway/devices/，
    由内置设备网关按 config/gateway.yaml 扫描加载。
    """
    from app.device_integrations import load_device_integrations
    from app.runtime import get_embedded_gateway

    load_device_integrations()
    get_embedded_gateway().ensure_loaded()

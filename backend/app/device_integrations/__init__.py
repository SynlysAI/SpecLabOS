"""设备集成插件扫描入口。"""

import importlib.util
import logging
from pathlib import Path
from types import ModuleType
from typing import Any

import yaml

from app.adapters.standard_api_config import (
    DEFAULT_TIMEOUT_SECONDS,
    STANDARD_ADAPTER_TYPE,
    StandardDeviceSpec,
    register_standard_device,
)
from app.adapters.standard_capabilities import (
    standard_capability_definitions,
    standard_capability_keys,
)
from app.core.config import DeviceItemSettings, get_settings
from app.devices.registry import register_capability, register_device
from app.domain.device import DeviceResource

logger = logging.getLogger(__name__)

_INTEGRATION_ROOT = Path(__file__).resolve().parent


def load_device_integrations() -> None:
    """扫描并加载设备集成目录。"""
    for integration_dir in _iter_integration_dirs():
        _load_integration_config(integration_dir)
        _load_integration_capabilities(integration_dir)


def _iter_integration_dirs() -> list[Path]:
    """遍历设备集成目录。

    Returns:
        包含 device.yaml 或 capabilities.py 的集成目录列表。
    """
    if not _INTEGRATION_ROOT.is_dir():
        return []
    return sorted(
        path for path in _INTEGRATION_ROOT.iterdir()
        if path.is_dir()
        and not path.name.startswith("_")
        and (
            (path / "device.yaml").is_file()
            or (path / "capabilities.py").is_file()
        )
    )


def _load_integration_config(integration_dir: Path) -> None:
    """加载单个集成目录中的设备定义。

    adapter_type 为 standard_api 的目录按标准接入处理：登记设备与接入信息，
    并按 vendor 自动登记一组标准能力，不需要 capabilities.py。

    Args:
        integration_dir: 设备集成目录。
    """
    config_file = integration_dir / "device.yaml"
    if not config_file.is_file():
        return
    raw_config = yaml.safe_load(config_file.read_text(encoding="utf-8"))
    if not isinstance(raw_config, dict):
        return

    device_type = str(raw_config.get("device_type") or "")
    category = str(raw_config.get("category") or "")
    adapter_type = raw_config.get("adapter_type")
    capabilities = raw_config.get("capabilities") or []
    instances = raw_config.get("instances") or {}
    if not isinstance(instances, dict):
        return

    is_standard = adapter_type == STANDARD_ADAPTER_TYPE
    vendor = str(raw_config.get("vendor") or "").strip()
    if is_standard and (not vendor or not category):
        logger.warning(
            "标准接入设备定义 %s 缺少 vendor 或 category，已跳过",
            config_file,
        )
        return
    # 标准设备的能力键是 {vendor}.{动作}，登记时就挂到设备上，取能力时按键匹配：
    # 同一厂商的多台设备各有分类，分类还可能与历史设备重名，按分类取会取错或取空
    default_capabilities = (
        standard_capability_keys(vendor) if is_standard else list(capabilities)
    )

    for device_id, instance_config in instances.items():
        if not isinstance(instance_config, dict):
            continue
        register_device(_build_device_resource(
            str(device_id),
            instance_config,
            device_type,
            category,
            adapter_type,
            default_capabilities,
        ))
        _register_instance_settings(str(device_id), instance_config)
        if is_standard:
            register_standard_device(StandardDeviceSpec(
                device_id=str(device_id),
                vendor=vendor,
                category=str(instance_config.get("category") or category),
                auth_type=str(instance_config.get("auth_type") or "bearer"),
                timeout_seconds=float(
                    instance_config.get("timeout_seconds") or DEFAULT_TIMEOUT_SECONDS
                ),
            ))

    if is_standard:
        for capability in standard_capability_definitions(vendor, category):
            register_capability(capability)


def _register_instance_settings(
    device_id: str,
    instance_config: dict[str, Any],
) -> None:
    """注册设备实例运行配置。

    Args:
        device_id: 设备标识。
        instance_config: 单台设备配置。
    """
    settings = get_settings()
    if device_id in settings.devices.items:
        return
    settings.devices.items[device_id] = DeviceItemSettings(
        enabled=instance_config.get("enabled"),
        image=str(instance_config.get("image") or ""),
        endpoints=dict(instance_config.get("endpoints") or {}),
        status_endpoints=list(instance_config.get("status_endpoints") or []),
        status_timeout_seconds=instance_config.get("status_timeout_seconds"),
        health_path=str(instance_config.get("health_path") or ""),
        health_device=str(instance_config.get("health_device") or ""),
    )


def _build_device_resource(
    device_id: str,
    instance_config: dict[str, Any],
    device_type: str,
    category: str,
    adapter_type: str | None,
    capabilities: list[str],
) -> DeviceResource:
    """构建设备资源实例。

    Args:
        device_id: 设备标识。
        instance_config: 单台设备配置。
        device_type: 默认设备类型。
        category: 默认设备分类。
        adapter_type: 默认适配器类型。
        capabilities: 默认能力列表。

    Returns:
        设备资源实例。
    """
    return DeviceResource(
        device_id=device_id,
        name=str(instance_config.get("name") or device_id),
        category=str(instance_config.get("category") or category),
        device_type=str(instance_config.get("device_type") or device_type),
        location=str(instance_config.get("location") or ""),
        enabled=bool(instance_config.get("enabled", True)),
        sim_mode=bool(instance_config.get("sim_mode", True)),
        adapter_type=instance_config.get("adapter_type") or adapter_type,
        capabilities=list(instance_config.get("capabilities") or capabilities),
    )


def _load_integration_capabilities(integration_dir: Path) -> ModuleType | None:
    """加载单个集成目录中的能力实现模块。

    Args:
        integration_dir: 设备集成目录。

    Returns:
        已加载的能力模块，不存在时返回 None。
    """
    capabilities_file = integration_dir / "capabilities.py"
    if not capabilities_file.is_file():
        return None
    module_name = f"app.device_integrations.{integration_dir.name}.capabilities"
    spec = importlib.util.spec_from_file_location(module_name, capabilities_file)
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

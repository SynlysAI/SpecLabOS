"""扫描并实例化设备包。"""

import importlib
import importlib.util
import inspect
import logging
import sys
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

import yaml

from app.device_gateway.config import GatewayConfig
from app.device_gateway.device_base import Device, DeviceInstance, DeviceProfile

logger = logging.getLogger(__name__)

DEFAULT_DEVICES_DIR = Path(__file__).resolve().parent / "devices"
# 设备包按这个前缀导入，避免与网关自身、测试目录里的同名包冲突
_MODULE_PREFIX = "device_packages"
_REQUIRED_PROFILE_FIELDS = ("device_type", "vendor", "category")


@dataclass(frozen=True)
class PackageSpec:
    """一个设备包：类型声明与设备类。"""

    name: str
    profile: DeviceProfile
    device_class: type[Device]


@dataclass(frozen=True)
class LoadedDevice:
    """加载好的一台设备实例。"""

    device: Device
    profile: DeviceProfile
    instance: DeviceInstance


class PackageError(Exception):
    """设备包不合法，或加载失败。"""


def load_package(package_dir: Path) -> PackageSpec:
    """加载一个设备包。

    Args:
        package_dir: 设备包目录，里面有 device.yaml、__init__.py 和 device.py。

    Returns:
        设备包的类型声明与设备类。

    Raises:
        PackageError: 缺文件、声明不合法、导入失败，或设备类不是恰好一个。
    """
    package_dir = Path(package_dir)
    name = package_dir.name
    profile = _load_profile(package_dir)
    module = _import_device_module(package_dir)
    return PackageSpec(
        name=name,
        profile=profile,
        device_class=_find_device_class(module, name),
    )


def scan_packages(devices_dir: Path) -> dict[str, PackageSpec]:
    """扫描设备包目录，下划线和点开头的目录不加载。

    一个包加载失败只跳过它，并记错误日志。

    Args:
        devices_dir: 设备包根目录。

    Returns:
        包名到设备包的映射，按包名排序。
    """
    packages: dict[str, PackageSpec] = {}
    if not devices_dir.is_dir():
        return packages
    for path in sorted(devices_dir.iterdir()):
        if not path.is_dir() or path.name.startswith(("_", ".")):
            continue
        try:
            packages[path.name] = load_package(path)
        except PackageError as exc:
            logger.error("设备包 %s 加载失败，已跳过：%s", path.name, exc)
        except Exception:  # noqa: BLE001 - 任何单个包的问题都不能炸掉整个扫描
            logger.exception("设备包 %s 加载失败，已跳过", path.name)
    return packages


def build_devices(
    config: GatewayConfig,
    devices_dir: Path = DEFAULT_DEVICES_DIR,
) -> list[LoadedDevice]:
    """按配置实例化设备。

    停用的实例不加载；包不存在或实例化失败的实例被跳过，不影响其它设备。

    Args:
        config: 网关配置。
        devices_dir: 设备包根目录。

    Returns:
        加载好的设备实例列表，顺序同配置。
    """
    packages = scan_packages(Path(devices_dir))
    loaded: list[LoadedDevice] = []
    for device_id, instance_config in config.devices.items():
        if not instance_config.enabled:
            continue
        package = packages.get(instance_config.package)
        if package is None:
            logger.error(
                "设备 %s 用的设备包 %s 不存在或加载失败，已跳过",
                device_id,
                instance_config.package,
            )
            continue
        instance = DeviceInstance(
            device_id=device_id,
            package=instance_config.package,
            name=instance_config.name or device_id,
            location=instance_config.location,
            display_order=instance_config.display_order,
            sim=instance_config.sim,
            timeout_seconds=instance_config.timeout_seconds,
            status_timeout_seconds=instance_config.status_timeout_seconds,
            endpoints=dict(instance_config.endpoints),
        )
        try:
            device = package.device_class(instance, package.profile)
        except Exception:  # noqa: BLE001 - 设备包构造失败只影响它自己
            logger.exception("设备 %s 实例化失败，已跳过", device_id)
            continue
        loaded.append(
            LoadedDevice(device=device, profile=package.profile, instance=instance)
        )
    return loaded


def _load_profile(package_dir: Path) -> DeviceProfile:
    """读取并校验设备包的类型声明。

    Args:
        package_dir: 设备包目录。

    Returns:
        类型声明。

    Raises:
        PackageError: 缺少 device.yaml、文件读不了（含不是 UTF-8 编码）、内容不是对象或缺少必填字段。
    """
    name = package_dir.name
    config_file = package_dir / "device.yaml"
    if not config_file.is_file():
        raise PackageError(f"设备包 {name} 缺少 device.yaml")
    try:
        text = config_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise PackageError(f"设备包 {name} 的 device.yaml 无法读取，需要 UTF-8 编码：{exc}") from exc
    try:
        raw = yaml.safe_load(text) or {}
    except yaml.YAMLError as exc:
        raise PackageError(f"设备包 {name} 的 device.yaml 不是合法的 YAML：{exc}") from exc
    if not isinstance(raw, dict):
        raise PackageError(f"设备包 {name} 的 device.yaml 顶层必须是对象")
    missing = [
        field_name
        for field_name in _REQUIRED_PROFILE_FIELDS
        if not str(raw.get(field_name) or "").strip()
    ]
    if missing:
        raise PackageError(f"设备包 {name} 的 device.yaml 缺少字段：{', '.join(missing)}")
    device_type = str(raw["device_type"]).strip()
    return DeviceProfile(
        device_type=device_type,
        vendor=str(raw["vendor"]).strip(),
        model=str(raw.get("model") or device_type).strip(),
        category=str(raw["category"]).strip(),
        description=str(raw.get("description") or "").strip(),
    )


def _import_device_module(package_dir: Path) -> ModuleType:
    """把设备包目录当成 Python 包，导入它的 device 模块。

    每次都重新导入，因为测试里会复制出内容不同的同名包。

    Args:
        package_dir: 设备包目录。

    Returns:
        device 模块。

    Raises:
        PackageError: 缺少 __init__.py，或导入时出错。
    """
    name = package_dir.name
    module_name = f"{_MODULE_PREFIX}.{name}"
    _forget_modules(module_name)
    init_file = package_dir / "__init__.py"
    if not init_file.is_file():
        raise PackageError(f"设备包 {name} 缺少 __init__.py")
    spec = importlib.util.spec_from_file_location(
        module_name,
        init_file,
        submodule_search_locations=[str(package_dir)],
    )
    if spec is None or spec.loader is None:
        raise PackageError(f"设备包 {name} 无法作为 Python 包导入")
    package_module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = package_module
    try:
        spec.loader.exec_module(package_module)
        return importlib.import_module(f"{module_name}.device")
    except Exception as exc:  # noqa: BLE001 - 设备包里的任何导入错误都按包不合法处理
        _forget_modules(module_name)
        raise PackageError(f"设备包 {name} 导入失败：{exc}") from exc


def _find_device_class(module: ModuleType, name: str) -> type[Device]:
    """在 device 模块里找出唯一一个定义在该模块里的设备类。

    Args:
        module: device 模块。
        name: 包名，用于错误说明。

    Returns:
        设备类。

    Raises:
        PackageError: 没有设备类，或设备类不止一个。
    """
    classes = [
        cls
        for _, cls in inspect.getmembers(module, inspect.isclass)
        if issubclass(cls, Device)
        and cls is not Device
        and cls.__module__ == module.__name__
    ]
    if not classes:
        raise PackageError(f"设备包 {name} 的 device.py 里没有 Device 的子类")
    if len(classes) > 1:
        names = ", ".join(sorted(cls.__name__ for cls in classes))
        raise PackageError(f"设备包 {name} 的 device.py 里有多个 Device 子类：{names}")
    return classes[0]


def _forget_modules(module_name: str) -> None:
    """清掉模块缓存里指定包及其子模块。

    Args:
        module_name: 包的模块名。
    """
    prefix = f"{module_name}."
    for cached in [
        key for key in sys.modules if key == module_name or key.startswith(prefix)
    ]:
        sys.modules.pop(cached, None)

"""设备包加载测试。"""

import shutil
from pathlib import Path

import pytest

from app.device_gateway.config import load_config
from app.device_gateway.device_base import Device
from app.device_gateway.loader import PackageError, build_devices, load_package, scan_packages
from tests.device_gateway.support import TEMPLATE_DIR, write_config

PROFILE = "device_type: Demo\nvendor: demo\ncategory: 示例\n"
MINIMAL_DEVICE = '''
"""最小设备包。"""

from app.device_gateway.device_base import Device, TaskContext, task_type


class MinimalDevice(Device):
    """最小设备。"""

    def get_status(self) -> dict:
        """总是空闲。"""
        return {"status": "IDLE"}

    @task_type("ping", name="连通测试")
    def ping(self, params: dict, task: TaskContext) -> dict:
        """回显。"""
        return {"ok": True}
'''


def _write_package(
    devices_dir: Path,
    name: str,
    device_source: str,
    profile: str | None = PROFILE,
) -> Path:
    """在临时目录里写一个设备包。

    Args:
        devices_dir: 设备包根目录。
        name: 包名。
        device_source: device.py 的内容。
        profile: device.yaml 的内容，缺省是合法的声明。

    Returns:
        设备包目录。
    """
    package_dir = devices_dir / name
    package_dir.mkdir(parents=True)
    (package_dir / "__init__.py").write_text("", encoding="utf-8")
    if profile is not None:
        (package_dir / "device.yaml").write_text(profile, encoding="utf-8")
    (package_dir / "device.py").write_text(device_source, encoding="utf-8")
    return package_dir


def test_load_package_reads_profile_and_device_class(tmp_path: Path) -> None:
    """读出设备包的类型声明，并找到唯一的设备类。"""
    spec = load_package(TEMPLATE_DIR)

    assert spec.name == "_template"
    assert spec.profile.device_type == "DemoSpectrometer"
    assert spec.profile.vendor == "demo"
    assert spec.profile.category == "示例设备"
    assert issubclass(spec.device_class, Device)


def test_load_package_reports_missing_device_yaml(tmp_path: Path) -> None:
    """缺少 device.yaml 时报错。"""
    package_dir = _write_package(tmp_path / "devices", "demo", MINIMAL_DEVICE, profile=None)

    with pytest.raises(PackageError, match="demo 缺少 device.yaml"):
        load_package(package_dir)


def test_load_package_reports_missing_profile_fields(tmp_path: Path) -> None:
    """类型声明缺字段时报错，并指出缺的是哪个。"""
    package_dir = _write_package(tmp_path / "devices", "demo", MINIMAL_DEVICE, "device_type: Demo\n")

    with pytest.raises(PackageError, match="缺少字段：vendor, category"):
        load_package(package_dir)


def test_load_package_reports_unreadable_device_yaml(tmp_path: Path) -> None:
    """device.yaml 不是 UTF-8 编码时（如厂商用 GBK 存的文件）报错。"""
    package_dir = _write_package(tmp_path / "devices", "demo", MINIMAL_DEVICE)
    (package_dir / "device.yaml").write_bytes("device_type: 演示\n".encode("gbk"))

    with pytest.raises(PackageError, match="无法读取"):
        load_package(package_dir)


def test_load_package_rejects_package_without_device_class(tmp_path: Path) -> None:
    """device.py 里没有 Device 的子类时报错。"""
    source = '"""没有设备类。"""\n\nVALUE = 1\n'
    package_dir = _write_package(tmp_path / "devices", "demo", source)

    with pytest.raises(PackageError, match="没有 Device 的子类"):
        load_package(package_dir)


def test_load_package_rejects_two_device_classes(tmp_path: Path) -> None:
    """device.py 里有两个 Device 的子类时报错，并列出类名。"""
    source = MINIMAL_DEVICE + (
        "\n\nclass AnotherDevice(Device):\n"
        '    """第二个。"""\n\n'
        "    def get_status(self) -> dict:\n"
        '        """总是空闲。"""\n'
        '        return {"status": "IDLE"}\n'
    )
    package_dir = _write_package(tmp_path / "devices", "demo", source)

    with pytest.raises(PackageError, match="有多个 Device 子类：AnotherDevice, MinimalDevice"):
        load_package(package_dir)


def test_load_package_reports_import_error(tmp_path: Path) -> None:
    """设备包里有导入错误时报错，带上原因。"""
    source = "import no_such_module_for_gateway_tests\n" + MINIMAL_DEVICE
    package_dir = _write_package(tmp_path / "devices", "demo", source)

    with pytest.raises(PackageError, match="导入失败"):
        load_package(package_dir)


def test_scan_packages_skips_underscore_dirs_and_isolates_bad_package(tmp_path: Path) -> None:
    """下划线开头的目录不加载；坏包被跳过，不影响同一目录里的好包。"""
    devices_dir = tmp_path / "devices"
    shutil.copytree(TEMPLATE_DIR, devices_dir / "demo")
    _write_package(devices_dir, "broken", "import no_such_module_for_gateway_tests\n")
    (devices_dir / "_hidden").mkdir()

    packages = scan_packages(devices_dir)

    assert list(packages) == ["demo"]


def test_scan_packages_isolates_unreadable_profile(tmp_path: Path) -> None:
    """device.yaml 读不了的坏包被跳过，不影响同一目录里的好包。"""
    devices_dir = tmp_path / "devices"
    shutil.copytree(TEMPLATE_DIR, devices_dir / "demo")
    bad_dir = devices_dir / "bad"
    bad_dir.mkdir()
    (bad_dir / "__init__.py").write_text("", encoding="utf-8")
    (bad_dir / "device.py").write_text(MINIMAL_DEVICE, encoding="utf-8")
    (bad_dir / "device.yaml").write_bytes("device_type: 演示\n".encode("gbk"))

    packages = scan_packages(devices_dir)

    assert list(packages) == ["demo"]


def test_build_devices_loads_enabled_instances_and_skips_failures(tmp_path: Path) -> None:
    """启用的实例被实例化，停用的不加载，包缺失的实例被跳过。"""
    devices_dir = tmp_path / "devices"
    shutil.copytree(TEMPLATE_DIR, devices_dir / "demo")
    config_file = write_config(
        tmp_path / "gateway.yaml",
        {
            "demo-01": {"package": "demo", "display_order": 3, "endpoints": {"address": "demo.local"}},
            "demo-02": {"package": "demo", "enabled": False},
            "ghost-01": {"package": "no-such-package"},
        },
    )
    config = load_config(config_file)

    loaded = build_devices(config, devices_dir)

    assert [item.device.device_id for item in loaded] == ["demo-01"]
    instance = loaded[0].instance
    assert instance.name == "demo-01"
    assert instance.display_order == 3
    assert instance.sim is False
    assert instance.timeout_seconds == 30.0
    assert instance.status_timeout_seconds is None
    assert instance.endpoints == {"address": "demo.local"}
    assert loaded[0].profile.device_type == "DemoSpectrometer"

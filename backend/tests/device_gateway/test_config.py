"""内置设备网关配置测试。"""

from pathlib import Path

import pytest

from app.device_gateway.config import ConfigError, load_config, load_optional_config
from tests.device_gateway.support import write_config


def test_load_config_reads_devices(tmp_path: Path) -> None:
    """读出设备实例配置，没写的字段取默认值。"""
    config_file = write_config(
        tmp_path / "gateway.yaml",
        {
            "raman_2278": {
                "package": "raman",
                "endpoints": {"capture_base_url": "http://127.0.0.1:7001"},
            }
        },
    )

    config = load_config(config_file)

    assert config.store.retention_days == 7
    instance = config.devices["raman_2278"]
    assert instance.package == "raman"
    assert instance.enabled is True
    assert instance.sim is False
    assert instance.timeout_seconds == 30.0
    assert instance.endpoints == {"capture_base_url": "http://127.0.0.1:7001"}


def test_load_config_resolves_relative_store_path_from_project_root(tmp_path: Path) -> None:
    """位于 config/gateway.yaml 下的相对 store.path 按项目根解析为绝对路径。"""
    config_file = write_config(
        tmp_path / "config" / "gateway.yaml",
        {"demo": {"package": "demo"}},
        store_path="data/gateway.sqlite3",
    )

    config = load_config(config_file)

    assert Path(config.store.path) == (tmp_path / "data" / "gateway.sqlite3").resolve()


def test_load_config_ignores_legacy_server_and_auth_sections(tmp_path: Path) -> None:
    """旧配置文件里残留的 server/auth 顶层节被兼容忽略，不影响加载。"""
    config_file = tmp_path / "gateway.yaml"
    config_file.write_text(
        "server:\n  port: 8030\nauth:\n  token_env: ''\ndevices:\n  demo:\n    package: demo\n",
        encoding="utf-8",
    )

    config = load_config(config_file)

    assert config.devices["demo"].package == "demo"


def test_load_config_reports_missing_required_field(tmp_path: Path) -> None:
    """实例没写 package 时报错，并指出是哪个字段。"""
    config_file = write_config(tmp_path / "gateway.yaml", {"demo": {"name": "示例"}})

    with pytest.raises(ConfigError) as exc_info:
        load_config(config_file)

    assert "devices.demo.package" in str(exc_info.value)


def test_load_config_rejects_unknown_device_field(tmp_path: Path) -> None:
    """设备实例写了不认识的字段时报错，避免拼错字段名后静默失效。"""
    config_file = write_config(
        tmp_path / "gateway.yaml",
        {"demo": {"package": "demo", "endpoint": {"a": "b"}}},
    )

    with pytest.raises(ConfigError) as exc_info:
        load_config(config_file)

    assert "devices.demo.endpoint" in str(exc_info.value)


def test_load_config_missing_file(tmp_path: Path) -> None:
    """配置文件不存在时报错。"""
    with pytest.raises(ConfigError) as exc_info:
        load_config(tmp_path / "no-such.yaml")

    assert "找不到设备网关配置文件" in str(exc_info.value)


def test_load_optional_config_returns_none_when_default_absent(
    tmp_path: Path, monkeypatch
) -> None:
    """默认路径下配置文件不存在时返回 None，显式指定不存在路径时仍报错。"""
    import app.device_gateway.config as config_module

    monkeypatch.delenv("DEVICE_GATEWAY_CONFIG", raising=False)
    monkeypatch.setattr(config_module, "DEFAULT_CONFIG_PATH", tmp_path / "absent.yaml")

    assert load_optional_config() is None
    with pytest.raises(ConfigError):
        load_optional_config(tmp_path / "absent.yaml")


def test_load_config_uses_env_path(tmp_path: Path, monkeypatch) -> None:
    """没传路径时读环境变量 DEVICE_GATEWAY_CONFIG 指向的文件。"""
    config_file = write_config(tmp_path / "env.yaml", {"demo": {"package": "demo"}})
    monkeypatch.setenv("DEVICE_GATEWAY_CONFIG", str(config_file))

    assert load_config().devices["demo"].package == "demo"


def test_load_config_rejects_non_mapping(tmp_path: Path) -> None:
    """配置顶层不是对象时报错。"""
    config_file = tmp_path / "gateway.yaml"
    config_file.write_text("- a\n- b\n", encoding="utf-8")

    with pytest.raises(ConfigError) as exc_info:
        load_config(config_file)

    assert "顶层必须是对象" in str(exc_info.value)


def test_load_config_rejects_non_utf8_file(tmp_path: Path) -> None:
    """非 UTF-8 编码的配置文件报 ConfigError 并提示需要 UTF-8。"""
    config_file = tmp_path / "gateway.yaml"
    config_file.write_bytes(
        "devices:\n  demo:\n    package: demo\n    name: 中文名称\n".encode("gbk")
    )

    with pytest.raises(ConfigError) as exc_info:
        load_config(config_file)

    assert "UTF-8" in str(exc_info.value)

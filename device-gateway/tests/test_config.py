"""网关配置测试。"""

from pathlib import Path

import pytest

from gateway.config import ConfigError, load_config

from tests.support import write_config


def test_load_config_reads_devices(tmp_path: Path) -> None:
    """读出设备实例配置，没写的字段取默认值。"""
    config_file = write_config(
        tmp_path / "gateway.yaml",
        {"raman_2278": {"package": "raman", "endpoints": {"capture_base_url": "http://127.0.0.1:7001"}}},
    )

    config = load_config(config_file)

    assert config.server.port == 8030
    assert config.store.retention_days == 7
    instance = config.devices["raman_2278"]
    assert instance.package == "raman"
    assert instance.enabled is True
    assert instance.sim is False
    assert instance.timeout_seconds == 30.0
    assert instance.endpoints == {"capture_base_url": "http://127.0.0.1:7001"}


def test_load_config_reports_missing_required_field(tmp_path: Path) -> None:
    """实例没写 package 时报错，并指出是哪个字段。"""
    config_file = write_config(tmp_path / "gateway.yaml", {"demo": {"name": "示例"}})

    with pytest.raises(ConfigError) as exc_info:
        load_config(config_file)

    assert "devices.demo.package" in str(exc_info.value)


def test_load_config_rejects_unknown_field(tmp_path: Path) -> None:
    """写了不认识的字段时报错，避免拼错字段名后静默失效。"""
    config_file = write_config(
        tmp_path / "gateway.yaml", {"demo": {"package": "demo", "endpoint": {"a": "b"}}}
    )

    with pytest.raises(ConfigError) as exc_info:
        load_config(config_file)

    assert "devices.demo.endpoint" in str(exc_info.value)


def test_load_config_missing_file(tmp_path: Path) -> None:
    """配置文件不存在时报错。"""
    with pytest.raises(ConfigError) as exc_info:
        load_config(tmp_path / "no-such.yaml")

    assert "找不到网关配置文件" in str(exc_info.value)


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
    config_file.write_bytes("devices:\n  demo:\n    package: demo\n    name: 中文名称\n".encode("gbk"))

    with pytest.raises(ConfigError) as exc_info:
        load_config(config_file)

    assert "UTF-8" in str(exc_info.value)

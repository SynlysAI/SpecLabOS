"""设备网关配置。"""

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "gateway.yaml"
CONFIG_PATH_ENV = "DEVICE_GATEWAY_CONFIG"


class ServerConfig(BaseModel):
    """服务监听配置。"""

    model_config = ConfigDict(extra="forbid")

    host: str = "0.0.0.0"
    port: int = Field(default=8030, ge=1, le=65535)


class AuthConfig(BaseModel):
    """鉴权配置。"""

    model_config = ConfigDict(extra="forbid")

    # 存放访问令牌的环境变量名；为空时不校验，仅限开发环境
    token_env: str = ""


class StoreConfig(BaseModel):
    """任务账本配置。"""

    model_config = ConfigDict(extra="forbid")

    # SQLite 文件路径，":memory:" 表示只用内存
    path: str = "data/gateway.sqlite3"
    retention_days: int = Field(default=7, ge=1)


class DeviceInstanceConfig(BaseModel):
    """一台设备实例的配置。"""

    model_config = ConfigDict(extra="forbid")

    # 对应 devices/ 下的设备包目录名
    package: str
    name: str = ""
    location: str = ""
    display_order: int | None = None
    enabled: bool = True
    sim: bool = False
    timeout_seconds: float = Field(default=30.0, gt=0)
    status_timeout_seconds: float | None = Field(default=None, gt=0)
    endpoints: dict[str, str] = Field(default_factory=dict)


class GatewayConfig(BaseModel):
    """网关的总配置。"""

    model_config = ConfigDict(extra="forbid")

    server: ServerConfig = Field(default_factory=ServerConfig)
    auth: AuthConfig = Field(default_factory=AuthConfig)
    store: StoreConfig = Field(default_factory=StoreConfig)
    devices: dict[str, DeviceInstanceConfig] = Field(default_factory=dict)


class ConfigError(Exception):
    """配置文件找不到或内容不合法。"""


def load_config(path: str | Path | None = None) -> GatewayConfig:
    """读取并校验网关配置。

    Args:
        path: 配置文件路径；为 None 时先看环境变量 DEVICE_GATEWAY_CONFIG，再看默认路径。

    Returns:
        校验通过的配置。

    Raises:
        ConfigError: 找不到配置文件，或内容不合法。
    """
    if path is None:
        env_path = os.environ.get(CONFIG_PATH_ENV, "").strip()
        path = Path(env_path) if env_path else DEFAULT_CONFIG_PATH
    path = Path(path)
    if not path.is_file():
        raise ConfigError(f"找不到网关配置文件：{path}")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(f"网关配置文件无法读取，需要 UTF-8 编码：{path}：{exc}") from exc
    try:
        raw = yaml.safe_load(text) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"网关配置文件不是合法的 YAML：{path}：{exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"网关配置文件顶层必须是对象：{path}")
    try:
        return GatewayConfig.model_validate(raw)
    except ValidationError as exc:
        raise ConfigError(f"网关配置不合法（{path}）：{_format_error(exc)}") from exc


def _format_error(error: ValidationError) -> str:
    """把字段校验错误整理成一行说明。

    Args:
        error: Pydantic 的校验错误。

    Returns:
        形如"devices.raman_2278.package: Field required"的说明，多处错误用分号隔开。
    """
    parts = []
    for item in error.errors():
        location = ".".join(str(part) for part in item.get("loc", ())) or "(根)"
        parts.append(f"{location}: {item.get('msg', '')}")
    return "；".join(parts)

"""内置设备网关配置加载模块。"""

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

# 默认配置文件位于项目根目录下的 config/gateway.yaml
PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "gateway.yaml"
CONFIG_PATH_ENV = "DEVICE_GATEWAY_CONFIG"


class StoreConfig(BaseModel):
    """任务账本配置。"""

    model_config = ConfigDict(extra="forbid")

    # SQLite 文件路径，":memory:" 表示只用内存
    path: str = "data/gateway.sqlite3"
    retention_days: int = Field(default=7, ge=1)


class DeviceInstanceConfig(BaseModel):
    """一台设备实例的配置。"""

    model_config = ConfigDict(extra="forbid")

    # 对应 device_gateway/devices/ 下的设备包目录名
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
    """内置设备网关总配置。

    顶层允许忽略多余字段（如旧独立部署遗留的 server/auth），
    但 store 与单台设备实例配置仍严格校验字段名。
    """

    model_config = ConfigDict(extra="ignore")

    store: StoreConfig = Field(default_factory=StoreConfig)
    devices: dict[str, DeviceInstanceConfig] = Field(default_factory=dict)


class ConfigError(Exception):
    """配置文件找不到或内容不合法。"""


def resolve_config_path(path: str | Path | None = None) -> Path:
    """解析设备网关配置文件路径。

    Args:
        path: 显式传入的配置文件路径；为 None 时优先读环境变量 DEVICE_GATEWAY_CONFIG，
            未设置时使用项目根目录下的 config/gateway.yaml。

    Returns:
        解析后的配置文件路径。
    """
    if path is not None:
        return Path(path)
    env_path = os.environ.get(CONFIG_PATH_ENV, "").strip()
    return Path(env_path) if env_path else DEFAULT_CONFIG_PATH


def load_config(path: str | Path | None = None) -> GatewayConfig:
    """读取并校验设备网关配置。

    Args:
        path: 配置文件路径；为 None 时按默认规则查找。

    Returns:
        校验通过的配置对象，相对的 store.path 会按配置文件所属目录解析为绝对路径。

    Raises:
        ConfigError: 找不到配置文件，或内容不合法。
    """
    config_file = resolve_config_path(path)
    if not config_file.is_file():
        raise ConfigError(f"找不到设备网关配置文件：{config_file}")
    try:
        text = config_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(
            f"设备网关配置文件无法读取，需要 UTF-8 编码：{config_file}：{exc}"
        ) from exc
    try:
        raw = yaml.safe_load(text) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"设备网关配置文件不是合法的 YAML：{config_file}：{exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"设备网关配置文件顶层必须是对象：{config_file}")
    try:
        config = GatewayConfig.model_validate(raw)
    except ValidationError as exc:
        raise ConfigError(
            f"设备网关配置不合法（{config_file}）：{_format_error(exc)}"
        ) from exc
    return _resolve_store_path(config, config_file)


def load_optional_config(path: str | Path | None = None) -> GatewayConfig | None:
    """读取设备网关配置；默认路径下配置文件不存在时返回 None。

    显式指定了 path 或环境变量 DEVICE_GATEWAY_CONFIG 但文件不存在时仍抛 ConfigError，
    避免拼错路径被静默吞掉。

    Args:
        path: 可选配置文件路径。

    Returns:
        配置对象；默认配置文件不存在时返回 None。
    """
    explicit = path is not None or bool(os.environ.get(CONFIG_PATH_ENV, "").strip())
    config_file = resolve_config_path(path)
    if not explicit and not config_file.is_file():
        return None
    return load_config(config_file)


def _resolve_store_path(config: GatewayConfig, config_file: Path) -> GatewayConfig:
    """将相对的 SQLite 账本路径解析为绝对路径，避免依赖进程当前工作目录。

    如果配置文件在 <root>/config/gateway.yaml，则以 <root> 为基准解析；
    否则以配置文件所在目录为基准解析。

    Args:
        config: 已校验的配置对象。
        config_file: 配置文件路径。

    Returns:
        store.path 已规范化的配置对象。
    """
    raw_path = (config.store.path or "").strip()
    if not raw_path or raw_path == ":memory:":
        return config
    store_path = Path(raw_path)
    if store_path.is_absolute():
        return config
    resolved_file = config_file.resolve()
    base_dir = (
        resolved_file.parent.parent
        if resolved_file.parent.name == "config"
        else resolved_file.parent
    )
    resolved_store = str((base_dir / store_path).resolve())
    return config.model_copy(
        update={"store": config.store.model_copy(update={"path": resolved_store})}
    )


def _format_error(error: ValidationError) -> str:
    """把字段校验错误整理成一行说明。

    Args:
        error: Pydantic 的校验错误。

    Returns:
        多处错误用分号隔开的可读说明。
    """
    parts = []
    for item in error.errors():
        location = ".".join(str(part) for part in item.get("loc", ())) or "(根)"
        parts.append(f"{location}: {item.get('msg', '')}")
    return "；".join(parts)

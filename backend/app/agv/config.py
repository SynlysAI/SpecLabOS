"""工站群配置：一个工站群里的设备工站、小车与调度系统的接入参数。

调度系统按工站名称识别位置（点位信息由调度系统那边配置），所以一个工站群只需要写清楚
有哪些工站、工站在调度系统里登记的名称，以及这个群的小车。
"""

import logging
import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

logger = logging.getLogger(__name__)

# 配置文件默认在项目根目录的 config/ 下
PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "station_groups.yaml"
# 指定配置文件路径的环境变量
CONFIG_PATH_ENV = "STATION_GROUPS_CONFIG"
# 设为 0 时后端启动不自动加载工站群配置，测试隔离用
AUTO_LOAD_ENV = "STATION_GROUPS_AUTO_LOAD"
# 已实现适配的调度系统厂商
SUPPORTED_VENDORS: tuple[str, ...] = ("xinsong",)
# AGV 归属的取值
AGV_OWNERS: tuple[str, ...] = ("source_station", "target_station", "shared")


class StationGroupConfigError(Exception):
    """工站群配置文件找不到或内容不合法。"""


class StationPointConfig(BaseModel):
    """工站作业点的补充参数：调度系统按工站名称就能找到位置，通常不用配。

    只有调度系统仍然要求传地图点位或操作码时才需要填。
    """

    model_config = ConfigDict(extra="forbid")

    # 调度系统地图上的点位编号，接口要求是数字；不配时请求里不带 target
    point: int | None = None
    # 料口描述，没有特殊要求时为 *
    port: str = "*"
    # 操作码：车载设备的动作定义，由调度系统厂商提供；不配时传空串
    option_code: str = ""

    @field_validator("point", mode="before")
    @classmethod
    def _coerce_point(cls, value):
        """接受数字、纯数字字符串或空值。

        Args:
            value: 配置里的原始值。

        Returns:
            整数点位编号；没有配置时为 None。

        Raises:
            ValueError: 不是数字。
        """
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        if isinstance(value, bool):
            raise ValueError("点位编号必须是数字")
        if isinstance(value, int):
            return value
        text = str(value).strip()
        if text.isdigit():
            return int(text)
        raise ValueError("点位编号必须是数字")

    @field_validator("port", "option_code")
    @classmethod
    def _clean_text(cls, value: str) -> str:
        """去掉料口与操作码首尾的空白。

        Args:
            value: 原始文本。

        Returns:
            清理后的文本。
        """
        return str(value or "").strip()


class StationConfig(BaseModel):
    """工站群里的一台设备工站。"""

    model_config = ConfigDict(extra="forbid")

    # 调度系统里登记的工站名称：下发转运时只给起终点的工站名称，小车按名称找到位置
    name: str
    # 工站自带的小车编号，为空时用群里的公共小车
    agv_serial: str = ""
    # 取料侧的补充参数，通常不配
    pick: StationPointConfig | None = None
    # 放料侧的补充参数，不配时与取料侧相同
    drop: StationPointConfig | None = None

    @field_validator("name")
    @classmethod
    def _require_name(cls, value: str) -> str:
        """工站名称不能为空，它要原样发给调度系统。

        Args:
            value: 工站名称。

        Returns:
            去掉首尾空白的工站名称。

        Raises:
            ValueError: 名称为空。
        """
        text = str(value or "").strip()
        if not text:
            raise ValueError("工站名称不能为空，需要与调度系统里登记的名称一致")
        return text

    @field_validator("agv_serial")
    @classmethod
    def _clean_agv_serial(cls, value: str) -> str:
        """去掉小车编号首尾的空白。

        Args:
            value: 小车编号。

        Returns:
            清理后的小车编号。
        """
        return str(value or "").strip()

    def pick_point(self) -> StationPointConfig:
        """取料侧的补充参数。

        Returns:
            补充参数，没有配置时是全默认值。
        """
        return self.pick or StationPointConfig()

    def drop_point(self) -> StationPointConfig:
        """放料侧的补充参数，没有单独配置时与取料侧相同。

        Returns:
            补充参数。
        """
        return self.drop or self.pick or StationPointConfig()


class AgvConfig(BaseModel):
    """一台 AGV 小车。"""

    model_config = ConfigDict(extra="forbid")

    # 调度系统里的小车编号，接口里的 AGV_serial
    serial: str
    name: str = ""
    # 机器人类型，接口要求任务只能由对应类型的小车执行
    robot_type: str

    @field_validator("serial", "robot_type")
    @classmethod
    def _clean_text(cls, value: str) -> str:
        """编号与类型不能为空。

        Args:
            value: 原始文本。

        Returns:
            去掉首尾空白的文本。

        Raises:
            ValueError: 文本为空。
        """
        text = str(value or "").strip()
        if not text:
            raise ValueError("不能为空")
        return text


class SchedulerConfig(BaseModel):
    """工站群共用的调度系统。"""

    model_config = ConfigDict(extra="forbid")

    vendor: str = "xinsong"
    # 上位机调用调度系统的地址，新松默认端口 9999
    base_url: str
    # 单次请求的超时时间（秒）
    timeout_seconds: float = Field(default=10.0, gt=0)
    # 存放回调共享密钥的环境变量名；留空时不校验回调方
    callback_token_env: str = ""

    @field_validator("base_url")
    @classmethod
    def _clean_base_url(cls, value: str) -> str:
        """校验调度系统地址。

        Args:
            value: 地址文本。

        Returns:
            去掉末尾斜杠的地址。

        Raises:
            ValueError: 地址为空或不带协议头。
        """
        text = str(value or "").strip().rstrip("/")
        if not text:
            raise ValueError("调度系统地址不能为空")
        if "://" not in text:
            raise ValueError("调度系统地址需要带 http:// 或 https://")
        return text


class StationGroupConfig(BaseModel):
    """一个工站群：同一张地图、同一套调度系统下的工站与小车。"""

    model_config = ConfigDict(extra="forbid")

    name: str = ""
    description: str = ""
    scheduler: SchedulerConfig
    # 车身库位类型，接口里的 cargo_type
    cargo_type: str = ""
    # 公共小车编号，AGV 归属为“公共”时使用
    default_agv_serial: str = ""
    # 转运的默认超时时间（秒）
    default_timeout_seconds: int = Field(default=1800, ge=1)
    # 小车，键是小车编号
    agvs: dict[str, AgvConfig] = Field(default_factory=dict)
    # 工站，键是平台里的设备标识
    stations: dict[str, StationConfig] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _fill_agv_serials(cls, data: Any):
        """小车条目没写编号时，用它所在的键当编号，配置里就不用重复写一遍。

        Args:
            data: 原始配置数据。

        Returns:
            补全小车编号后的配置数据。
        """
        if isinstance(data, dict) and isinstance(data.get("agvs"), dict):
            agvs = {}
            for serial, item in data["agvs"].items():
                # YAML 会把不带引号的数字键读成整数，统一成文本
                key = str(serial).strip()
                if isinstance(item, dict) and not str(item.get("serial") or "").strip():
                    item = {"serial": key, **item}
                agvs[key] = item
            data = {**data, "agvs": agvs}
        return data

    @model_validator(mode="after")
    def _check_references(self) -> "StationGroupConfig":
        """校验厂商受支持，公共小车与工站自带的小车都在小车表里。

        Returns:
            校验后的配置。

        Raises:
            ValueError: 引用了不存在的小车或厂商不受支持。
        """
        if self.scheduler.vendor not in SUPPORTED_VENDORS:
            raise ValueError(
                f"不支持的调度系统厂商 {self.scheduler.vendor}，目前只有 {', '.join(SUPPORTED_VENDORS)}"
            )
        if self.default_agv_serial and self.default_agv_serial not in self.agvs:
            raise ValueError(f"公共小车 {self.default_agv_serial} 不在 agvs 里")
        for station_key, station in self.stations.items():
            if station.agv_serial and station.agv_serial not in self.agvs:
                raise ValueError(
                    f"工站 {station_key} 自带的小车 {station.agv_serial} 不在 agvs 里"
                )
        return self

    def resolve_agv(
        self,
        owner: str,
        source_station: str,
        target_station: str,
    ) -> AgvConfig:
        """按 AGV 归属取执行这次转运的小车。

        Args:
            owner: AGV 归属，source_station、target_station 或 shared。
            source_station: 起点工站的设备标识。
            target_station: 终点工站的设备标识。

        Returns:
            执行的小车。

        Raises:
            StationGroupConfigError: 归属不认识，或对应的小车没有配置。
        """
        if owner == "shared":
            serial = self.default_agv_serial
        else:
            station_key = source_station if owner == "source_station" else target_station
            if owner not in AGV_OWNERS:
                raise StationGroupConfigError(f"不认识的 AGV 归属：{owner}")
            station = self.stations.get(station_key)
            serial = station.agv_serial if station is not None else ""
            if not serial:
                raise StationGroupConfigError(
                    f"工站 {station_key} 没有配置自带小车，无法按“工站自带”调度"
                )
        agv = self.agvs.get(serial or "")
        if agv is None:
            raise StationGroupConfigError(
                f"工站群没有配置编号为 {serial or '（空）'} 的小车"
            )
        return agv


class StationGroupsFile(BaseModel):
    """工站群配置文件的顶层结构。"""

    model_config = ConfigDict(extra="forbid")

    groups: dict[str, StationGroupConfig] = Field(default_factory=dict)


def resolve_config_path(path: str | Path | None = None) -> Path:
    """解析工站群配置文件路径。

    Args:
        path: 显式传入的路径；为 None 时先看环境变量 STATION_GROUPS_CONFIG，
            未设置时用项目根目录下的 config/station_groups.yaml。

    Returns:
        配置文件路径。
    """
    if path is not None:
        return Path(path)
    env_path = os.environ.get(CONFIG_PATH_ENV, "").strip()
    return Path(env_path) if env_path else DEFAULT_CONFIG_PATH


def load_station_groups(path: str | Path | None = None) -> dict[str, StationGroupConfig]:
    """读取并校验工站群配置。

    Args:
        path: 配置文件路径；为 None 时按默认规则查找。

    Returns:
        工站群标识到配置的映射。

    Raises:
        StationGroupConfigError: 找不到配置文件，或内容不合法。
    """
    config_file = resolve_config_path(path)
    if not config_file.is_file():
        raise StationGroupConfigError(f"找不到工站群配置文件：{config_file}")
    try:
        text = config_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise StationGroupConfigError(
            f"工站群配置文件无法读取，需要 UTF-8 编码：{config_file}：{exc}"
        ) from exc
    try:
        raw = yaml.safe_load(text) or {}
    except yaml.YAMLError as exc:
        raise StationGroupConfigError(
            f"工站群配置文件不是合法的 YAML：{config_file}：{exc}"
        ) from exc
    if not isinstance(raw, dict):
        raise StationGroupConfigError(f"工站群配置文件顶层必须是对象：{config_file}")
    try:
        parsed = StationGroupsFile.model_validate(raw)
    except ValueError as exc:
        raise StationGroupConfigError(
            f"工站群配置不合法（{config_file}）：{_format_error(exc)}"
        ) from exc
    return dict(parsed.groups)


def _format_error(error: Exception) -> str:
    """把配置校验错误整理成一行说明。

    Args:
        error: Pydantic 的校验错误。

    Returns:
        多处错误用分号隔开的可读说明。
    """
    parts = []
    for item in getattr(error, "errors", lambda: [])():
        location = ".".join(str(part) for part in item.get("loc", ())) or "(根)"
        parts.append(f"{location}: {item.get('msg', '')}")
    return "；".join(parts) or str(error)

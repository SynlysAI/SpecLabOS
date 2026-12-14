"""工站群配置测试。"""

import pytest

from app.agv import config as config_module
from app.agv.config import (
    StationGroupConfig,
    StationGroupConfigError,
    load_station_groups,
)
from app.agv.registry import StationGroupRegistry

GROUP = {
    "name": "测试工站群",
    "scheduler": {"vendor": "xinsong", "base_url": "http://127.0.0.1:9999/"},
    "cargo_type": "mgz",
    "default_agv_serial": "1",
    "agvs": {"1": {"serial": "1", "robot_type": "10"}, "2": {"serial": "2", "robot_type": "20"}},
    "stations": {
        "nmr_2278": {"name": " 核磁共振仪 "},
        "pi_2278": {
            "name": "PI合成系统",
            "agv_serial": "2",
            "pick": {"point": "636", "port": "1", "option_code": " 2,2 "},
            "drop": {"point": 637, "option_code": "3,3"},
        },
    },
}


def _write(tmp_path, groups: dict, name: str = "station_groups.yaml"):
    """写一份工站群配置文件。"""
    import yaml

    config_file = tmp_path / name
    config_file.write_text(yaml.safe_dump({"groups": groups}, allow_unicode=True), encoding="utf-8")
    return config_file


def test_load_groups_reads_stations_agvs_and_defaults(tmp_path) -> None:
    """读出工站群：工站名称去掉空白，不配点位也能加载，补充参数缺省时取默认值。"""
    config_file = _write(tmp_path, {"lab_a": GROUP})

    groups = load_station_groups(config_file)

    group = groups["lab_a"]
    assert group.scheduler.base_url == "http://127.0.0.1:9999"
    assert group.scheduler.vendor == "xinsong"
    nmr = group.stations["nmr_2278"]
    assert nmr.name == "核磁共振仪"
    assert nmr.pick_point().point is None
    assert nmr.pick_point().option_code == ""
    assert nmr.pick_point().port == "*"
    assert nmr.drop_point().point is None
    pi = group.stations["pi_2278"]
    assert pi.agv_serial == "2"
    assert pi.pick_point().point == 636
    assert pi.pick_point().option_code == "2,2"
    assert pi.drop_point().point == 637
    assert set(group.agvs) == {"1", "2"}


@pytest.mark.parametrize(
    "mutate, fragment",
    [
        (lambda g: g["scheduler"].__setitem__("vendor", "other"), "不支持的调度系统厂商"),
        (lambda g: g.__setitem__("default_agv_serial", "9"), "不在 agvs 里"),
        (lambda g: g["stations"]["pi_2278"].__setitem__("agv_serial", "9"), "自带的小车"),
        (lambda g: g["stations"]["nmr_2278"].__setitem__("name", " "), "工站名称不能为空"),
        (lambda g: g["stations"]["nmr_2278"].pop("name"), "Field required"),
        (
            lambda g: g["stations"]["nmr_2278"].setdefault("pick", {}).__setitem__("point", "A-1"),
            "点位编号必须是数字",
        ),
        (lambda g: g["stations"]["nmr_2278"].setdefault("pick", {}).__setitem__("port", 1), "Input should be a valid string"),
        (lambda g: g["stations"]["nmr_2278"].__setitem__("endpoint", {}), "Extra inputs are not permitted"),
        (lambda g: g["scheduler"].__setitem__("base_url", "127.0.0.1:9999"), "需要带 http://"),
    ],
)
def test_invalid_group_reports_which_field(tmp_path, mutate, fragment) -> None:
    """配置不合法时报出是哪个字段、错在哪。"""
    group = {
        "name": "x",
        "scheduler": {"vendor": "xinsong", "base_url": "http://127.0.0.1:9999"},
        "default_agv_serial": "1",
        "agvs": {"1": {"serial": "1", "robot_type": "10"}},
        "stations": {
            "nmr_2278": {"name": "核磁"},
            "pi_2278": {"name": "PI", "agv_serial": "1"},
        },
    }
    mutate(group)

    with pytest.raises(StationGroupConfigError) as exc_info:
        load_station_groups(_write(tmp_path, {"lab_a": group}))

    assert fragment in str(exc_info.value)


def test_resolve_agv_by_owner() -> None:
    """公共、起点工站自带、终点工站自带三种归属各取对应的小车。"""
    group = StationGroupConfig.model_validate(GROUP)

    assert group.resolve_agv("shared", "nmr_2278", "pi_2278").serial == "1"
    assert group.resolve_agv("target_station", "nmr_2278", "pi_2278").serial == "2"
    assert group.resolve_agv("source_station", "pi_2278", "nmr_2278").serial == "2"
    with pytest.raises(StationGroupConfigError, match="没有配置自带小车"):
        group.resolve_agv("source_station", "nmr_2278", "pi_2278")
    with pytest.raises(StationGroupConfigError, match="不认识的 AGV 归属"):
        group.resolve_agv("nobody", "pi_2278", "nmr_2278")


def test_agv_serial_defaults_to_its_key() -> None:
    """小车条目没写编号时用它所在的键，键被 YAML 读成数字也没关系。"""
    group = StationGroupConfig.model_validate(
        {
            "scheduler": {"base_url": "http://127.0.0.1:9999"},
            "agvs": {2: {"robot_type": "10"}, "3": {"serial": " 3 ", "robot_type": "10"}},
        }
    )

    assert sorted(group.agvs) == ["2", "3"]
    assert group.agvs["2"].serial == "2"
    assert group.agvs["3"].robot_type == "10"


def test_registry_treats_missing_default_file_as_no_groups(tmp_path, monkeypatch) -> None:
    """默认路径下没有配置文件时按“没有工站群”处理；显式指定的文件不存在才报错。"""
    monkeypatch.setattr(config_module, "DEFAULT_CONFIG_PATH", tmp_path / "absent.yaml")
    registry = StationGroupRegistry()

    assert registry.ensure_loaded() == {}
    assert registry.is_loaded is True
    with pytest.raises(StationGroupConfigError, match="找不到工站群配置文件"):
        StationGroupRegistry().load(tmp_path / "absent.yaml")


def test_registry_loads_and_replaces(tmp_path) -> None:
    """配置表能读文件，也能整体替换，取不到的工站群返回 None。"""
    config_file = _write(tmp_path, {"lab_a": GROUP})
    registry = StationGroupRegistry()

    loaded = registry.load(config_file)

    assert set(loaded) == {"lab_a"}
    assert registry.get("lab_a").name == "测试工站群"
    assert registry.get("nope") is None
    registry.replace({})
    assert registry.list() == {}


def test_example_config_in_repository_is_valid() -> None:
    """仓库里的配置样例本身必须是合法的，照着填不会踩坑。"""
    example = config_module.PROJECT_ROOT / "config" / "station_groups.example.yaml"

    groups = load_station_groups(example)

    assert groups["lab_a"].stations["nmr_2278"].name == "核磁共振仪"
    assert groups["lab_a"].stations["nmr_2278"].drop_point().point is None
    assert groups["lab_a"].resolve_agv("shared", "nmr_2278", "pi_2278").serial == "1"
    assert groups["lab_a"].resolve_agv("source_station", "nmr_2278", "pi_2278").serial == "1"


def test_bad_files_report_config_error(tmp_path) -> None:
    """顶层不是对象、文件不存在、编码不对都报配置错误而不是裸异常。"""
    bad = tmp_path / "bad.yaml"
    bad.write_text("- a\n", encoding="utf-8")
    with pytest.raises(StationGroupConfigError, match="顶层必须是对象"):
        load_station_groups(bad)

    with pytest.raises(StationGroupConfigError, match="找不到工站群配置文件"):
        load_station_groups(tmp_path / "absent.yaml")

    gbk = tmp_path / "gbk.yaml"
    gbk.write_bytes("groups:\n  lab_a:\n    name: 中文\n".encode("gbk"))
    with pytest.raises(StationGroupConfigError, match="UTF-8"):
        load_station_groups(gbk)

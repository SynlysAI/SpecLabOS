"""测试辅助：写配置、复制模板包、装配应用、起假的厂商服务。"""

import shutil
from pathlib import Path

import yaml
from fastapi import FastAPI

from gateway.app import create_app

ROOT_DIR = Path(__file__).resolve().parent.parent
TEMPLATE_DIR = ROOT_DIR / "devices" / "_template"


def write_config(
    path: Path,
    devices: dict | None = None,
    *,
    token_env: str = "",
    store_path: str = ":memory:",
) -> Path:
    """写一份网关配置文件。

    Args:
        path: 配置文件路径。
        devices: devices 一节的内容。
        token_env: 存放访问令牌的环境变量名。
        store_path: 任务账本路径，默认用内存库。

    Returns:
        配置文件路径。
    """
    content = {
        "server": {"host": "127.0.0.1", "port": 8030},
        "auth": {"token_env": token_env},
        "store": {"path": store_path, "retention_days": 7},
        "devices": devices or {},
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(content, allow_unicode=True), encoding="utf-8")
    return path


def prepare_demo_package(tmp_path: Path) -> Path:
    """把设备包模板复制成 tmp_path/devices/demo。

    Args:
        tmp_path: 临时目录。

    Returns:
        设备包根目录。
    """
    devices_dir = tmp_path / "devices"
    shutil.copytree(TEMPLATE_DIR, devices_dir / "demo", dirs_exist_ok=True)
    return devices_dir


def build_app(
    tmp_path: Path,
    devices: dict | None = None,
    *,
    token_env: str = "",
    devices_dir: Path | None = None,
    store_path: str = ":memory:",
) -> FastAPI:
    """用临时配置装配一个网关应用。

    Args:
        tmp_path: 临时目录。
        devices: devices 一节的内容；为 None 时装一台来自模板包的设备 demo-01。
        token_env: 存放访问令牌的环境变量名。
        devices_dir: 设备包根目录；为 None 时用临时目录里复制的模板包。
        store_path: 任务账本路径。

    Returns:
        网关应用。
    """
    if devices is None:
        devices = {"demo-01": {"package": "demo"}}
    if devices_dir is None:
        devices_dir = prepare_demo_package(tmp_path)
    config_file = write_config(
        tmp_path / "gateway.yaml",
        devices,
        token_env=token_env,
        store_path=store_path,
    )
    return create_app(
        config_file,
        devices_dir=devices_dir,
        start_background=False,
    )

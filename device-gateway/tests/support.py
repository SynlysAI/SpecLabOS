"""测试辅助：写配置、复制模板包、装配应用、起假的厂商服务。"""

from pathlib import Path

import yaml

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

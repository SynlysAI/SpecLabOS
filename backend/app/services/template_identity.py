"""模板标识规则与版本递增。

SmartAccess 画布服务里有一份同样的规则；两套模板合并时再收拢到一起，
这里先供工作流模板使用。
"""

import re

TEMPLATE_ID_PATTERN = re.compile(r"^[\w\-]{2,64}$")
TEMPLATE_VERSION_PATTERN = re.compile(r"^[A-Za-z0-9_.\-]{1,32}$")
RESERVED_TEMPLATE_IDS = frozenset({"new"})


def validate_template_identity(template_id: str, template_version: str) -> str:
    """校验模板 ID 与版本。

    Args:
        template_id: 模板 ID。
        template_version: 模板版本。

    Returns:
        不合法时返回中文说明；合法时返回空串。
    """
    if not TEMPLATE_ID_PATTERN.fullmatch(template_id) or template_id in RESERVED_TEMPLATE_IDS:
        return "模板 ID 只能为中文、字母、数字、-、_，长度 2 到 64，且不能是保留字 new"
    if (
        not TEMPLATE_VERSION_PATTERN.fullmatch(template_version)
        or template_version in {".", ".."}
        or template_version.endswith(".")
    ):
        return "模板版本只能为字母、数字、.、-、_，长度 1 到 32，且不能是 . 或 ..、不能以 . 结尾"
    return ""


def next_version(version: str) -> str:
    """计算建议的下一个版本。

    Args:
        version: 当前版本。

    Returns:
        三段数字版本升补丁号；其余在末尾追加 .1。
    """
    parts = version.split(".")
    if len(parts) == 3 and all(part.isdigit() for part in parts):
        parts[2] = str(int(parts[2]) + 1)
        return ".".join(parts)
    return f"{version}.1"

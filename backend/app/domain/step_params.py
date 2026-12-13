"""步骤参数里的引用与运行时输入。"""

import json
import re
from typing import Any, Callable

# 内置的等待步骤，不对应任何设备能力
BUILTIN_WAIT_ACTION = "system.wait"
# 运行时输入占位符，下发时替换成用户填写的值
RUNTIME_INPUT_PLACEHOLDER = "{input}"

# 引用写法：${步骤ID.字段路径}，字段路径支持点号与下标
REFERENCE_PATTERN = re.compile(r"\$\{([A-Za-z0-9_\-]+)\.([A-Za-z0-9_\-\.\[\]]+)\}")
# 任何写成 ${…} 的内容，用来找出写法不对的引用
REFERENCE_LIKE_PATTERN = re.compile(r"\$\{[^}]*\}")
_PATH_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_\-]+|\[\d+\]")


class StepParamReferenceError(ValueError):
    """参数引用无法解析。"""


def resolve_step_params(value: Any, previous_results: dict[str, dict]) -> Any:
    """递归解析参数里的引用。

    整串就是一个引用时结果沿用原值的类型；引用嵌在更长的文本里时按文本拼接。

    Args:
        value: 参数值，可以是字典、列表或基本类型。
        previous_results: 前面已完成步骤的结果，键是步骤 ID。

    Returns:
        解析后的参数值。

    Raises:
        StepParamReferenceError: 引用的步骤或字段不存在。
    """
    if isinstance(value, str):
        return _resolve_string(value, previous_results)
    if isinstance(value, dict):
        return {
            key: resolve_step_params(item, previous_results)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [resolve_step_params(item, previous_results) for item in value]
    return value


def collect_reference_step_ids(value: Any) -> list[tuple[str, str]]:
    """列出参数里引用的步骤。

    Args:
        value: 参数值。

    Returns:
        元组列表，每项是（步骤 ID，引用原文）。
    """
    found: list[tuple[str, str]] = []

    def visit(text: str, _path: str) -> None:
        for match in REFERENCE_PATTERN.finditer(text):
            found.append((match.group(1), match.group(0)))

    _walk(value, "", visit)
    return found


def collect_malformed_references(value: Any) -> list[str]:
    """找出写法不完整的引用。

    Args:
        value: 参数值。

    Returns:
        不符合 ${步骤ID.字段路径} 写法的引用原文列表。
    """
    malformed: list[str] = []

    def visit(text: str, _path: str) -> None:
        for token in REFERENCE_LIKE_PATTERN.findall(text):
            if not REFERENCE_PATTERN.fullmatch(token):
                malformed.append(token)

    _walk(value, "", visit)
    return malformed


def extract_runtime_input_keys(steps: list[dict]) -> list[str]:
    """提取步骤参数里含运行时输入占位符的位置。

    Args:
        steps: 工作流步骤列表。

    Returns:
        键列表，每项形如 <步骤ID>.params.<参数路径>。
    """
    keys: list[str] = []
    for step in steps or []:
        step_id = str((step or {}).get("step_id") or "")
        _walk(
            (step or {}).get("params") or {},
            f"{step_id}.params" if step_id else "params",
            lambda text, path: keys.append(path)
            if RUNTIME_INPUT_PLACEHOLDER in text
            else None,
        )
    return keys


def resolve_runtime_inputs(
    steps: list[dict],
    runtime_inputs: dict[str, str] | None,
) -> list[dict]:
    """用运行时输入替换步骤参数里的占位符。

    Args:
        steps: 工作流步骤列表。
        runtime_inputs: 运行时输入，键是 extract_runtime_input_keys 给出的键。

    Returns:
        替换后的新步骤列表，原列表不被修改。

    Raises:
        ValueError: 有占位符没有对应的输入。
    """
    inputs = runtime_inputs or {}
    keys = extract_runtime_input_keys(steps)
    missing = [key for key in keys if not str(inputs.get(key) or "").strip()]
    if missing:
        raise ValueError("缺少运行时输入：" + "、".join(missing))
    resolved: list[dict] = []
    for step in steps or []:
        step_id = str((step or {}).get("step_id") or "")
        new_step = dict(step or {})
        new_step["params"] = _replace_inputs(
            (step or {}).get("params") or {},
            f"{step_id}.params" if step_id else "params",
            inputs,
        )
        resolved.append(new_step)
    return resolved


def _walk(value: Any, path: str, visit: Callable[[str, str], None]) -> None:
    """遍历参数里的每个字符串，连同它的路径一起交给回调。

    Args:
        value: 参数值。
        path: 当前位置对应的运行时输入键前缀。
        visit: 回调，入参是字符串与它的键。
    """
    if isinstance(value, str):
        visit(value, path)
    elif isinstance(value, dict):
        for key, item in value.items():
            _walk(item, f"{path}.{key}" if path else str(key), visit)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _walk(item, f"{path}[{index}]" if path else f"[{index}]", visit)


def _resolve_string(text: str, previous_results: dict[str, dict]) -> Any:
    """解析一个字符串里的引用。

    整串就是一个引用时返回取到的原值；引用嵌在更长的文本里时按文本拼接。

    Args:
        text: 参数里的一个字符串。
        previous_results: 前面已完成步骤的结果，键是步骤 ID。

    Returns:
        解析后的值。
    """
    match = REFERENCE_PATTERN.fullmatch(text.strip())
    if match:
        return _lookup_result(match.group(1), match.group(2), previous_results, text)
    return REFERENCE_PATTERN.sub(
        lambda item: _to_text(
            _lookup_result(item.group(1), item.group(2), previous_results, item.group(0))
        ),
        text,
    )


def _to_text(value: Any) -> str:
    """把引用取到的值拼进文本。

    Args:
        value: 引用取到的值。

    Returns:
        对象、列表、布尔值与空值按 JSON 文本拼接，设备接口能直接读；其余按普通文本。
    """
    if isinstance(value, (dict, list)) or value is None or isinstance(value, bool):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _lookup_result(
    step_id: str,
    path: str,
    previous_results: dict[str, dict],
    source: str,
) -> Any:
    """取前序步骤结果里的某个字段。

    Args:
        step_id: 被引用的步骤 ID。
        path: 字段路径。
        previous_results: 前面已完成步骤的结果。
        source: 引用原文，用于错误说明。

    Returns:
        字段的值。

    Raises:
        StepParamReferenceError: 步骤不存在、没有结果，或字段不存在。
    """
    result = previous_results.get(step_id)
    if not isinstance(result, dict):
        raise StepParamReferenceError(
            f"参数引用 {source} 无法解析：步骤 {step_id} 不存在或尚未完成"
        )
    try:
        return _get_path(result, path)
    except (KeyError, IndexError, TypeError) as exc:
        raise StepParamReferenceError(
            f"参数引用 {source} 无法解析：步骤 {step_id} 的结果里没有 {path}"
        ) from exc


def _get_path(data: Any, path: str) -> Any:
    """按点号与下标取值。

    Args:
        data: 被取值的数据。
        path: 字段路径，如 result.items[0].id。

    Returns:
        取到的值。

    Raises:
        KeyError: 字段不存在。
        IndexError: 下标越界。
        TypeError: 路径与数据形状对不上。
    """
    current = data
    for token in _PATH_TOKEN_PATTERN.findall(path):
        if token.startswith("["):
            if not isinstance(current, list):
                raise TypeError("路径里用了下标，但取到的不是列表")
            current = current[int(token[1:-1])]
        else:
            if not isinstance(current, dict) or token not in current:
                raise KeyError(token)
            current = current[token]
    return current


def _replace_inputs(
    value: Any,
    path: str,
    runtime_inputs: dict[str, str],
) -> Any:
    """递归替换参数里的运行时输入占位符。

    Args:
        value: 参数值。
        path: 当前位置对应的运行时输入键。
        runtime_inputs: 运行时输入，键是 extract_runtime_input_keys 给出的键。

    Returns:
        替换后的新值，原值不被修改。
    """
    if isinstance(value, str):
        if RUNTIME_INPUT_PLACEHOLDER not in value:
            return value
        return value.replace(
            RUNTIME_INPUT_PLACEHOLDER,
            str(runtime_inputs.get(path, "")),
        )
    if isinstance(value, dict):
        return {
            key: _replace_inputs(item, f"{path}.{key}" if path else str(key), runtime_inputs)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [
            _replace_inputs(item, f"{path}[{index}]" if path else f"[{index}]", runtime_inputs)
            for index, item in enumerate(value)
        ]
    return value

"""步骤参数引用与运行时输入测试。"""

import pytest

from app.domain.step_params import (
    StepParamReferenceError,
    collect_malformed_references,
    collect_reference_step_ids,
    extract_runtime_input_keys,
    resolve_runtime_inputs,
    resolve_step_params,
)

RESULTS = {
    "step-1": {"task_id": 7, "result": {"items": [{"id": "a-1"}]}},
    "step-2": {"task_id": "T-2"},
}


def test_whole_reference_keeps_original_type() -> None:
    """整串就是一个引用时，结果沿用原值的类型。"""
    assert resolve_step_params("${step-1.task_id}", RESULTS) == 7


def test_embedded_reference_is_interpolated_as_text() -> None:
    """引用嵌在文本里时按文本拼接。"""
    assert resolve_step_params("T-${step-1.task_id}", RESULTS) == "T-7"


def test_embedded_reference_renders_objects_as_json() -> None:
    """引用嵌在文本里且取到对象、列表或布尔值时按 JSON 拼接，不用 Python 的表示。"""
    results = {"step-1": {"data": {"a": 1}, "items": [1, 2], "ok": True, "nothing": None}}

    assert resolve_step_params("结果 ${step-1.data}", results) == '结果 {"a": 1}'
    assert resolve_step_params("列表 ${step-1.items}", results) == "列表 [1, 2]"
    assert resolve_step_params("成功 ${step-1.ok}", results) == "成功 true"
    assert resolve_step_params("为空 ${step-1.nothing}", results) == "为空 null"


def test_reference_supports_nested_path_and_index() -> None:
    """字段路径支持多层与下标。"""
    assert resolve_step_params("${step-1.result.items[0].id}", RESULTS) == "a-1"


def test_reference_resolves_inside_nested_params() -> None:
    """嵌套在字典和列表里的引用也会被解析。"""
    params = {"a": ["${step-1.task_id}"], "b": {"c": "${step-1.task_id}", "d": 3}}

    resolved = resolve_step_params(params, RESULTS)

    assert resolved == {"a": [7], "b": {"c": 7, "d": 3}}


def test_reference_to_missing_step_fails() -> None:
    """引用的步骤不存在时给出原因。"""
    with pytest.raises(StepParamReferenceError) as exc_info:
        resolve_step_params("${step-9.task_id}", RESULTS)

    assert "step-9" in str(exc_info.value)
    assert "不存在" in str(exc_info.value)


def test_reference_to_missing_field_fails() -> None:
    """引用的字段在前序结果里没有时给出原因。"""
    with pytest.raises(StepParamReferenceError) as exc_info:
        resolve_step_params("${step-1.nothing}", RESULTS)

    assert "nothing" in str(exc_info.value)


def test_text_without_reference_is_untouched() -> None:
    """不是引用写法的文本原样保留。"""
    text = "浓度 5 ${not-a-ref {input}"

    assert resolve_step_params(text, RESULTS) == text


def test_collect_reference_step_ids_lists_targets() -> None:
    """列出参数里引用了哪些步骤。"""
    params = {"task_id": "${step-1.task_id}", "note": "见 ${step-2.name}", "n": 1}

    assert collect_reference_step_ids(params) == [
        ("step-1", "${step-1.task_id}"),
        ("step-2", "${step-2.name}"),
    ]


def test_collect_malformed_references_flags_bad_syntax() -> None:
    """写得不完整的引用被找出来，写对了的不算。"""
    params = {"a": "${step-1}", "b": "${step-1.task_id}", "c": "价格 $5 {input}"}

    assert collect_malformed_references(params) == ["${step-1}"]


def test_extract_runtime_input_keys_uses_step_and_param_path() -> None:
    """运行时输入的键由步骤 ID 加参数路径组成。"""
    steps = [
        {
            "step_id": "step-1",
            "params": {
                "task_type": "x",
                "params": {"sample_name": "样品 {input}", "scans": 3},
            },
        },
        {"step_id": "step-2", "params": {"items": [{"name": "{input}"}]}},
    ]

    assert extract_runtime_input_keys(steps) == [
        "step-1.params.params.sample_name",
        "step-2.params.items[0].name",
    ]


def test_resolve_runtime_inputs_replaces_placeholders() -> None:
    """用运行时输入替换占位符，不改原模板。"""
    steps = [{"step_id": "step-1", "params": {"sample_name": "样品 {input}"}}]

    resolved = resolve_runtime_inputs(steps, {"step-1.params.sample_name": "A-3"})

    assert resolved[0]["params"] == {"sample_name": "样品 A-3"}
    assert steps[0]["params"] == {"sample_name": "样品 {input}"}


def test_resolve_runtime_inputs_rejects_missing_values() -> None:
    """缺少运行时输入时列出缺的是哪一项。"""
    steps = [{"step_id": "step-1", "params": {"sample_name": "{input}"}}]

    with pytest.raises(ValueError) as exc_info:
        resolve_runtime_inputs(steps, {})

    assert "step-1.params.sample_name" in str(exc_info.value)

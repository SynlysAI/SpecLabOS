"""SmartAccess 画布校验与转换测试。"""

import pytest

from app.schemas.smartaccess_canvas import CanvasGraph
from app.services.canvas_graph import CanvasChainError, chain_order
from app.services.smartaccess_canvas_service import (
    graph_to_workflow,
    next_version,
    validate_graph,
)

DEVICE = {
    "device_id": "dev-1",
    "node_id": "pc-workstation",
    "anchors_revision": "sha256:a",
    "anchors": {
        "profile_id": "dev-1",
        "views": [
            {"view_id": "main", "anchors": [{"id": "开始按钮"}, {"id": "样品编号"}]},
            {"view_id": "detail", "anchors": [{"id": "状态栏"}]},
        ],
    },
}


def _node(node_id: str, node_type: str, **data) -> dict:
    """构造画布节点。"""
    node = {"id": node_id, "type": node_type, "position": {"x": 0, "y": 0}}
    if data:
        node["data"] = data
    return node


def _edge(source: str, target: str) -> dict:
    """构造画布连线。"""
    return {"id": f"{source}-{target}", "source": source, "target": target}


def _graph(nodes: list[dict], edges: list[dict]) -> CanvasGraph:
    """构造画布。"""
    return CanvasGraph.model_validate(
        {"device_id": "dev-1", "nodes": nodes, "edges": edges}
    )


def _valid_graph() -> CanvasGraph:
    """构造一条合法的单链画布。"""
    return _graph(
        [
            _node("n1", "start"),
            _node("n2", "click", viewId="main", anchorId="开始按钮"),
            _node("n3", "type", viewId="main", anchorId="样品编号", value="{input}"),
            _node(
                "n4",
                "ocr",
                viewId="detail",
                anchorId="状态栏",
                matchMode="contains",
                expectedText="Running",
            ),
            _node("n5", "wait", waitSeconds=2),
            _node("n6", "end"),
        ],
        [
            _edge("n1", "n2"),
            _edge("n2", "n3"),
            _edge("n3", "n4"),
            _edge("n4", "n5"),
            _edge("n5", "n6"),
        ],
    )


def test_chain_order_returns_action_nodes_in_order() -> None:
    """单链按顺序返回动作节点，不含起止节点。"""
    order = chain_order(_valid_graph())
    assert [node.id for node in order] == ["n2", "n3", "n4", "n5"]


@pytest.mark.parametrize(
    ("nodes", "edges", "node_id"),
    [
        ([_node("n1", "click", anchorId="开始按钮")], [], ""),  # 缺少起止节点
        (
            [_node("n1", "start"), _node("n2", "end"), _node("n3", "end")],
            [],
            "",
        ),
        (
            [
                _node("n1", "start"),
                _node("n2", "click", anchorId="开始按钮"),
                _node("n3", "click", anchorId="开始按钮"),
                _node("n4", "end"),
            ],
            [_edge("n1", "n2"), _edge("n1", "n3")],
            "n1",
        ),
        (
            [_node("n1", "start"), _node("n2", "click", anchorId="开始按钮"), _node("n3", "end")],
            [_edge("n1", "n2"), _edge("n3", "n2")],
            "n3",
        ),
        (
            [
                _node("n1", "start"),
                _node("n2", "click", anchorId="开始按钮"),
                _node("n3", "end"),
                _node("n4", "wait", waitSeconds=1),
            ],
            [_edge("n1", "n2"), _edge("n2", "n3")],
            "n4",
        ),
    ],
)
def test_chain_order_rejects_broken_chain(
    nodes: list[dict],
    edges: list[dict],
    node_id: str,
) -> None:
    """不是单链时抛错并指出节点。"""
    with pytest.raises(CanvasChainError) as exc_info:
        chain_order(_graph(nodes, edges))
    assert exc_info.value.node_id == node_id


def test_graph_to_workflow_matches_station_shape() -> None:
    """生成的工作流与站端发布的模板同形。"""
    workflow = graph_to_workflow(
        _valid_graph(),
        template_id="wf_demo",
        template_version="1.0.0",
        author="xiaoxu",
    )
    assert workflow["metadata"] == {
        "workflow_id": "wf_demo",
        "anchor_profile": "dev-1",
        "author": "xiaoxu",
        "lifecycle_state": "Published",
        "template_id": "wf_demo",
        "template_version": "1.0.0",
    }
    steps = workflow["steps"]
    assert [step["id"] for step in steps] == ["step_1", "step_2", "step_3", "step_4"]
    assert steps[0] == {
        "id": "step_1",
        "action": "click",
        "anchor_id": "开始按钮",
        "view_id": "main",
        "requires_confirmation": False,
        "wait_seconds": 1.0,
    }
    assert steps[1]["value"] == "{input}"
    assert steps[1]["input_mode"] == "free"
    assert "increment_rule" not in steps[1]
    assert steps[2] == {
        "id": "step_3",
        "action": "ocr",
        "anchor_id": "状态栏",
        "view_id": "detail",
        "requires_confirmation": False,
        "wait_seconds": 1.0,
        "match_mode": "contains",
        "expected_text": "Running",
        "expected_candidates": [],
        "timeout_seconds": 10.0,
        "poll_interval_seconds": 0.5,
    }
    assert steps[3] == {
        "id": "step_4",
        "action": "wait",
        "view_id": "main",
        "anchor_id": None,
        "wait_seconds": 2.0,
    }


def test_graph_to_workflow_keeps_increment_rule_and_hotkey() -> None:
    """递增规则与快捷键原样进入工作流。"""
    rule = {"pattern": "{date}-{counter:03d}", "start": 1, "cycle": False}
    graph = _graph(
        [
            _node("n1", "start"),
            _node(
                "n2",
                "type",
                anchorId="样品编号",
                value="",
                inputMode="incrementing",
                incrementRule=rule,
            ),
            _node("n3", "hotkey", anchorId="样品编号", value="ctrl+a"),
            _node("n4", "end"),
        ],
        [_edge("n1", "n2"), _edge("n2", "n3"), _edge("n3", "n4")],
    )
    steps = graph_to_workflow(
        graph, template_id="wf_x", template_version="1.0.0", author="a"
    )["steps"]
    assert steps[0]["input_mode"] == "incrementing"
    assert steps[0]["increment_rule"] == rule
    assert steps[1]["value"] == "ctrl+a"


def test_validate_graph_accepts_valid_chain() -> None:
    """合法画布没有问题。"""
    result = validate_graph(_valid_graph(), DEVICE)
    assert result.ok
    assert result.issues == []


def test_validate_graph_rejects_canvas_without_action_nodes() -> None:
    """起止直连、没有任何动作节点时判为不通过（站端对空步骤必拒）。"""
    graph = _graph(
        [_node("n1", "start"), _node("n2", "end")],
        [_edge("n1", "n2")],
    )
    result = validate_graph(graph, DEVICE)
    assert not result.ok
    assert "动作节点" in result.issues[0].message


def test_validate_graph_treats_top_level_anchors_as_main_view() -> None:
    """views 为空时顶层锚点属于 main 视图。"""
    device = {
        "device_id": "dev-1",
        "anchors": {"profile_id": "dev-1", "views": [], "anchors": [{"id": "按钮"}]},
    }
    graph = _graph(
        [
            _node("n1", "start"),
            _node("n2", "click", viewId="main", anchorId="按钮"),
            _node("n3", "end"),
        ],
        [_edge("n1", "n2"), _edge("n2", "n3")],
    )
    assert validate_graph(graph, device).ok


@pytest.mark.parametrize(
    ("data", "field"),
    [
        ({"viewId": "main", "anchorId": "不存在的锚点"}, "anchorId"),
        ({"viewId": "detail", "anchorId": "开始按钮"}, "anchorId"),
        ({"viewId": "main"}, "anchorId"),
    ],
)
def test_validate_graph_rejects_bad_anchor(data: dict, field: str) -> None:
    """锚点不存在、不在所选视图或缺失时报告问题。"""
    graph = _graph(
        [
            _node("n1", "start"),
            _node("n2", "click", **data),
            _node("n3", "end"),
        ],
        [_edge("n1", "n2"), _edge("n2", "n3")],
    )
    result = validate_graph(graph, DEVICE)
    assert not result.ok
    assert result.issues[0].node_id == "n2"
    assert result.issues[0].field == field


@pytest.mark.parametrize(
    ("node_type", "data", "field"),
    [
        ("type", {"anchorId": "样品编号", "value": ""}, "value"),
        ("hotkey", {"anchorId": "样品编号"}, "value"),
        ("ocr", {"anchorId": "状态栏", "matchMode": "contains"}, "expectedText"),
        ("ocr", {"anchorId": "状态栏", "matchMode": "regex", "expectedText": "("}, "expectedText"),
        ("wait", {"waitSeconds": 0}, "waitSeconds"),
        ("type", {"anchorId": "样品编号", "value": "a", "incrementRule": {"hack": 1}}, "incrementRule"),
    ],
)
def test_validate_graph_rejects_bad_fields(
    node_type: str,
    data: dict,
    field: str,
) -> None:
    """必填项缺失或取值非法时报告对应字段。"""
    graph = _graph(
        [_node("n1", "start"), _node("n2", node_type, **data), _node("n3", "end")],
        [_edge("n1", "n2"), _edge("n2", "n3")],
    )
    result = validate_graph(graph, DEVICE)
    assert not result.ok
    assert any(issue.field == field for issue in result.issues)


def test_validate_graph_reports_device_without_anchors() -> None:
    """设备未发布锚点配置时报告问题。"""
    graph = _graph(
        [_node("n1", "start"), _node("n2", "wait", waitSeconds=1), _node("n3", "end")],
        [_edge("n1", "n2"), _edge("n2", "n3")],
    )
    result = validate_graph(graph, {"device_id": "dev-1"})
    assert not result.ok
    assert "未发布锚点配置" in result.issues[0].message


def test_validate_graph_reports_chain_error_without_field_checks() -> None:
    """不是单链时只返回单链问题。"""
    graph = _graph(
        [
            _node("n1", "start"),
            _node("n2", "click"),
            _node("n3", "end"),
        ],
        [_edge("n1", "n2")],
    )
    result = validate_graph(graph, DEVICE)
    assert not result.ok
    assert len(result.issues) == 1
    assert result.issues[0].node_id == "n3"


@pytest.mark.parametrize(
    ("version", "expected"),
    [("1.0.0", "1.0.1"), ("2.5", "2.5.1"), ("v3", "v3.1"), ("1.9.9", "1.9.10")],
)
def test_next_version(version: str, expected: str) -> None:
    """三段数字版本升补丁号，其余追加 .1。"""
    assert next_version(version) == expected


_VALID_RULE = {
    "pattern": "{device_id}-{author}-{date}-{counter:03d}",
    "start": 1,
    "width": 3,
    "sequence_key": "default",
    "date_format": "%Y%m%d",
    "min_value": None,
    "max_value": None,
    "cycle": False,
}


def _incrementing_graph(rule: dict) -> CanvasGraph:
    """构造一个递增式输入节点带给定规则的单链画布。

    Args:
        rule: 覆盖在默认规则上的递增规则片段。

    Returns:
        画布。
    """
    return _graph(
        [
            _node("n1", "start"),
            _node(
                "n2",
                "type",
                viewId="main",
                anchorId="样品编号",
                inputMode="incrementing",
                incrementRule={**_VALID_RULE, **rule},
            ),
            _node("n3", "end"),
        ],
        [_edge("n1", "n2"), _edge("n2", "n3")],
    )


@pytest.mark.parametrize(
    "rule",
    [
        {"width": 0},
        {"width": "abc"},
        {"cycle": True},
        {"cycle": True, "max_value": 0, "start": 1},
        {"start": 5, "max_value": 3},
        {"sequence_key": "  "},
        {"pattern": "{device_id}-{dte}-{counter:03d}"},
        {"pattern": "{device_id}-{date}"},
        {"pattern": "{device_id}-{counter:xyz}"},
        {"date_format": "%Q"},
    ],
)
def test_validate_graph_rejects_bad_increment_rule(rule: dict) -> None:
    """递增规则与站端契约或运行时不兼容时，校验把问题记在 incrementRule 字段。"""
    result = validate_graph(_incrementing_graph(rule), DEVICE)
    assert not result.ok
    assert any(issue.field == "incrementRule" for issue in result.issues)


def test_validate_graph_accepts_valid_increment_rule() -> None:
    """合法的递增规则（含站端支持的全部占位符）通过校验。"""
    rule = {
        "pattern": "{workflow_id}-{workflow_name}-{session}-{counter:04d}",
        "start": 2,
        "width": 4,
        "max_value": 99,
        "cycle": True,
        "date_format": "%Y%m",
    }
    assert validate_graph(_incrementing_graph(rule), DEVICE).ok

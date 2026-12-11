"""共用画布单链规则测试。"""

from types import SimpleNamespace

import pytest

from app.services.canvas_graph import CanvasChainError, chain_order


def _node(node_id: str, node_type: str) -> SimpleNamespace:
    """构造只带单链判定所需字段的节点。"""
    return SimpleNamespace(id=node_id, type=node_type)


def _graph(nodes: list, edges: list) -> SimpleNamespace:
    """构造只带单链判定所需字段的画布。"""
    return SimpleNamespace(
        nodes=nodes,
        edges=[
            SimpleNamespace(source=source, target=target)
            for source, target in edges
        ],
    )


def test_chain_order_returns_action_nodes_between_start_and_end() -> None:
    """不依赖任何具体 Schema，也能按顺序返回起止之间的动作节点。"""
    graph = _graph(
        [_node("start", "start"), _node("a", "capability"), _node("b", "wait"), _node("end", "end")],
        [("start", "a"), ("a", "b"), ("b", "end")],
    )

    order = chain_order(graph)

    assert [node.id for node in order] == ["a", "b"]


def test_chain_order_rejects_fork() -> None:
    """动作节点有两条出线时判为不是单链，并指出这个节点。"""
    graph = _graph(
        [
            _node("start", "start"),
            _node("a", "capability"),
            _node("b", "capability"),
            _node("c", "capability"),
            _node("end", "end"),
        ],
        [("start", "a"), ("a", "b"), ("a", "c"), ("b", "end")],
    )

    with pytest.raises(CanvasChainError) as exc_info:
        chain_order(graph)

    assert exc_info.value.node_id == "a"
    assert "出线" in exc_info.value.message


def test_chain_order_rejects_cycle() -> None:
    """成环的图不是单链，一律拒绝。"""
    graph = _graph(
        [
            _node("start", "start"),
            _node("a", "capability"),
            _node("b", "capability"),
            _node("end", "end"),
        ],
        [("start", "a"), ("a", "b"), ("b", "a")],
    )

    with pytest.raises(CanvasChainError):
        chain_order(graph)

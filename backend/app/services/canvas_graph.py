"""画布的单链规则：SmartAccess 画布与 API 设备画布共用。"""

from typing import Protocol


class CanvasNodeLike(Protocol):
    """单链判定所需的节点字段。"""

    id: str
    type: str


class CanvasGraphLike(Protocol):
    """单链判定所需的画布字段。"""

    nodes: list
    edges: list


class CanvasChainError(Exception):
    """画布不满足单链时抛出，附带出问题的节点 ID。"""

    def __init__(self, node_id: str, message: str) -> None:
        """初始化单链错误。

        Args:
            node_id: 出问题的画布节点 ID；与具体节点无关时为空串。
            message: 中文说明。
        """
        super().__init__(message)
        self.node_id = node_id
        self.message = message


def chain_order(graph: CanvasGraphLike) -> list[CanvasNodeLike]:
    """返回单链上的动作节点（不含起止节点）。

    Args:
        graph: 画布，只需要带 nodes 与 edges；节点带 id 与 type，边带 source 与 target。

    Returns:
        按执行顺序排列的动作节点。

    Raises:
        CanvasChainError: 画布不是从开始到结束的一条线。
    """
    nodes = {node.id: node for node in graph.nodes}
    if len(nodes) != len(graph.nodes):
        seen: set[str] = set()
        duplicate = ""
        for node in graph.nodes:
            if node.id in seen:
                duplicate = node.id
                break
            seen.add(node.id)
        raise CanvasChainError(duplicate, "节点 ID 重复")
    starts = [node for node in graph.nodes if node.type == "start"]
    ends = [node for node in graph.nodes if node.type == "end"]
    if len(starts) != 1:
        raise CanvasChainError("", "画布必须恰好有一个开始节点")
    if len(ends) != 1:
        raise CanvasChainError("", "画布必须恰好有一个结束节点")
    outgoing: dict[str, list[str]] = {}
    incoming: dict[str, list[str]] = {}
    for edge in graph.edges:
        if edge.source not in nodes or edge.target not in nodes:
            raise CanvasChainError(edge.source, "连线引用了不存在的节点")
        outgoing.setdefault(edge.source, []).append(edge.target)
        incoming.setdefault(edge.target, []).append(edge.source)
    start = starts[0]
    end = ends[0]
    if incoming.get(start.id):
        raise CanvasChainError(start.id, "不能连线进入开始节点")
    if outgoing.get(end.id):
        raise CanvasChainError(end.id, "不能从结束节点连出")
    if len(outgoing.get(start.id, [])) != 1:
        raise CanvasChainError(start.id, "开始节点必须连出一条线")
    if len(incoming.get(end.id, [])) != 1:
        raise CanvasChainError(end.id, "结束节点必须连入一条线")
    for node in graph.nodes:
        if node.type in ("start", "end"):
            continue
        if len(incoming.get(node.id, [])) != 1:
            raise CanvasChainError(node.id, "每个动作节点必须有且只有一条入线")
        if len(outgoing.get(node.id, [])) != 1:
            raise CanvasChainError(node.id, "每个动作节点必须有且只有一条出线")
    order: list[CanvasNodeLike] = []
    visited = {start.id}
    current = start
    while True:
        if current.type == "end":
            break
        next_id = outgoing[current.id][0]
        if next_id in visited:
            raise CanvasChainError(next_id, "画布中存在环")
        visited.add(next_id)
        current = nodes[next_id]
        if current.type != "end":
            order.append(current)
    if len(visited) != len(nodes):
        orphan = next(node.id for node in graph.nodes if node.id not in visited)
        raise CanvasChainError(orphan, "存在未连入主链的节点")
    return order

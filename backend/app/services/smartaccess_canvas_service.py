"""SmartAccess 画布编排：单链判定、校验与工作流转换。"""

import re
from datetime import datetime, timezone
from string import Formatter
from typing import Any

from fastapi import HTTPException

from app.repositories.smartaccess_device_repository import SmartAccessDeviceRepository
from app.repositories.smartaccess_repository import (
    SmartAccessRepository,
    SmartAccessTemplateVersionExists,
)
from app.schemas.smartaccess_canvas import (
    CanvasGraph,
    CanvasIssue,
    CanvasNode,
    CanvasSaveRequest,
    CanvasValidationResponse,
)

TEMPLATE_ID_PATTERN = re.compile(r"^[\w\-]{2,64}$")
TEMPLATE_VERSION_PATTERN = re.compile(r"^[A-Za-z0-9_.\-]{1,32}$")
MAX_SECONDS = 3600
OCR_MATCH_MODES = ("contains", "equals", "regex", "not_empty", "none")
INCREMENT_RULE_KEYS = (
    "pattern",
    "start",
    "width",
    "sequence_key",
    "date_format",
    "min_value",
    "max_value",
    "cycle",
)
INCREMENT_PLACEHOLDERS = frozenset(
    {
        "device_id",
        "author",
        "date",
        "counter",
        "workflow_id",
        "workflow_name",
        "session",
    }
)
COUNTER_FORMAT_PATTERN = re.compile(r"0?\d*d")
RESERVED_TEMPLATE_IDS = frozenset({"new"})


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


def chain_order(graph: CanvasGraph) -> list[CanvasNode]:
    """返回单链上的动作节点（不含起止节点）。

    Args:
        graph: 画布。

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
    order: list[CanvasNode] = []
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


def validate_graph(graph: CanvasGraph, device: dict) -> CanvasValidationResponse:
    """校验画布能否转换成该设备可执行的工作流。

    Args:
        graph: 画布。
        device: 平台上的 SmartAccess 设备记录，含已发布的锚点配置。

    Returns:
        校验结果；单链不满足时只返回单链问题。
    """
    try:
        order = chain_order(graph)
    except CanvasChainError as exc:
        return CanvasValidationResponse(
            ok=False,
            issues=[CanvasIssue(node_id=exc.node_id, message=exc.message)],
        )
    if not order:
        return CanvasValidationResponse(
            ok=False,
            issues=[CanvasIssue(message="画布上还没有动作节点，请至少添加一个动作")],
        )
    anchors = device.get("anchors") or None
    if not anchors or not _has_any_anchor(anchors):
        return CanvasValidationResponse(
            ok=False,
            issues=[
                CanvasIssue(message="该设备未发布锚点配置，请在 SmartAccess 站端重新发布")
            ],
        )
    issues: list[CanvasIssue] = []
    for node in order:
        issues.extend(_validate_node(node, anchors))
    return CanvasValidationResponse(ok=not issues, issues=issues)


def graph_to_workflow(
    graph: CanvasGraph,
    *,
    template_id: str,
    template_version: str,
    author: str,
) -> dict:
    """把画布转换成与站端模板同形的工作流字典。

    Args:
        graph: 画布。
        template_id: 模板 ID。
        template_version: 模板版本。
        author: 创建人。

    Returns:
        工作流字典，可直接作为模板记录的 workflow 字段。

    Raises:
        CanvasChainError: 画布不是单链。
    """
    steps = [
        _step_from_node(node, index)
        for index, node in enumerate(chain_order(graph), start=1)
    ]
    return {
        "metadata": {
            "workflow_id": template_id,
            "anchor_profile": graph.device_id,
            "author": author,
            "lifecycle_state": "Published",
            "template_id": template_id,
            "template_version": template_version,
        },
        "steps": steps,
    }


def next_version(version: str) -> str:
    """计算建议的下一个版本。

    Args:
        version: 当前版本。

    Returns:
        三段数字版本升补丁号；其余在末尾追加 ``.1``。
    """
    parts = version.split(".")
    if len(parts) == 3 and all(part.isdigit() for part in parts):
        parts[2] = str(int(parts[2]) + 1)
        return ".".join(parts)
    return f"{version}.1"


def _has_any_anchor(anchors: dict) -> bool:
    """判断锚点配置里是否至少有一个锚点。"""
    return bool(_anchors_for_view(anchors, "main") or anchors.get("views"))


def _anchors_for_view(anchors: dict, view_id: str) -> list[dict]:
    """返回指定视图下的锚点列表。

    Args:
        anchors: 锚点配置。
        view_id: 视图 ID。

    Returns:
        该视图的锚点字典列表；视图不存在时为空列表。
    """
    views = anchors.get("views") or []
    for view in views:
        if str(view.get("view_id") or "") == view_id:
            return [item for item in (view.get("anchors") or []) if isinstance(item, dict)]
    if not views and view_id == "main":
        return [item for item in (anchors.get("anchors") or []) if isinstance(item, dict)]
    return []


def _validate_node(node: CanvasNode, anchors: dict) -> list[CanvasIssue]:
    """校验一个动作节点。

    Args:
        node: 动作节点。
        anchors: 锚点配置。

    Returns:
        问题列表；没有问题时为空列表。
    """
    data = node.data or {}
    issues: list[CanvasIssue] = []
    wait_seconds = _to_number(data.get("waitSeconds"), 1.0)
    if node.type == "wait":
        if wait_seconds <= 0 or wait_seconds > MAX_SECONDS:
            issues.append(
                CanvasIssue(
                    node_id=node.id,
                    field="waitSeconds",
                    message="等待时长需大于 0 且不超过 3600 秒",
                )
            )
        return issues
    view_id = str(data.get("viewId") or "main")
    anchor_id = str(data.get("anchorId") or "")
    if not anchor_id:
        issues.append(CanvasIssue(node_id=node.id, field="anchorId", message="请选择锚点"))
    elif anchor_id not in {
        str(item.get("id") or "") for item in _anchors_for_view(anchors, view_id)
    }:
        issues.append(
            CanvasIssue(
                node_id=node.id,
                field="anchorId",
                message=f"锚点「{anchor_id}」不在视图「{view_id}」中，设备锚点可能已更新",
            )
        )
    if wait_seconds < 0 or wait_seconds > MAX_SECONDS:
        issues.append(CanvasIssue(node_id=node.id, field="waitSeconds", message="动作后等待需在 0 到 3600 秒之间"))
    if node.type == "hotkey" and not str(data.get("value") or "").strip():
        issues.append(CanvasIssue(node_id=node.id, field="value", message="请填写快捷键"))
    if node.type == "type":
        input_mode = str(data.get("inputMode") or "free")
        # 递增式输入的值由规则在运行时生成，不要求填写输入值。
        if input_mode != "incrementing" and not str(data.get("value") or "").strip():
            issues.append(
                CanvasIssue(node_id=node.id, field="value", message="请填写输入值")
            )
        issues.extend(_validate_type_node(node, data))
    if node.type == "ocr":
        issues.extend(_validate_ocr_node(node, data))
    return issues


def _validate_type_node(node: CanvasNode, data: dict) -> list[CanvasIssue]:
    """校验输入节点的输入模式与递增规则。"""
    issues: list[CanvasIssue] = []
    input_mode = str(data.get("inputMode") or "free")
    if input_mode not in ("free", "incrementing"):
        issues.append(CanvasIssue(node_id=node.id, field="inputMode", message="输入模式只能是自由输入或递增式"))
    rule = data.get("incrementRule")
    if isinstance(rule, dict):
        unknown = [key for key in rule if key not in INCREMENT_RULE_KEYS]
        if unknown:
            issues.append(
                CanvasIssue(
                    node_id=node.id,
                    field="incrementRule",
                    message="递增规则含不支持的字段：" + "、".join(sorted(unknown)),
                )
            )
        issues.extend(_validate_increment_rule(rule, node))
    return issues


def _validate_increment_rule(rule: dict, node: CanvasNode) -> list[CanvasIssue]:
    """按站端契约与站端编辑器的规则校验递增规则。

    站端契约会直接拒绝不合法的规则；而模板占位符的错误要到站端运行时才暴露，
    那时前序步骤已经在仪器软件上执行过，所以在这里提前拦下。

    Args:
        rule: 画布上的递增规则。
        node: 所在节点。

    Returns:
        问题列表；没有问题时为空列表。
    """
    issues: list[CanvasIssue] = []

    def bad(message: str) -> None:
        issues.append(
            CanvasIssue(node_id=node.id, field="incrementRule", message=message)
        )

    def as_int(value: Any) -> int | None:
        """整数（布尔值不算）返回该整数，否则返回 None。"""
        if isinstance(value, bool) or not isinstance(value, int):
            return None
        return value

    start = as_int(rule.get("start", 1))
    width = as_int(rule.get("width", 3))
    min_value = as_int(rule.get("min_value"))
    max_value = as_int(rule.get("max_value"))
    for key, value, present, minimum in (
        ("start", start, "start" in rule, 0),
        ("width", width, "width" in rule, 1),
        ("min_value", min_value, rule.get("min_value") is not None, 0),
        ("max_value", max_value, rule.get("max_value") is not None, 0),
    ):
        if not present:
            continue
        if value is None:
            bad(f"递增规则的 {key} 必须是整数")
        elif value < minimum:
            bad(f"递增规则的 {key} 不能小于 {minimum}")
    sequence_key = rule.get("sequence_key", "default")
    if not isinstance(sequence_key, str) or not sequence_key.strip():
        bad("递增规则的变量名不能为空")
    date_format = rule.get("date_format", "%Y%m%d")
    if not isinstance(date_format, str) or not date_format:
        bad("递增规则的日期格式不能为空")
    else:
        try:
            datetime.now().strftime(date_format)
        except ValueError:
            bad("递增规则的日期格式不是合法的 strftime 指令")
    lower = min_value if min_value is not None else (start if start is not None else 1)
    if max_value is not None and max_value < lower:
        bad("递增规则的最大值不能小于最小值（未填最小值时取起始值）")
    if rule.get("cycle") and max_value is None:
        bad("递增规则开启循环时必须填写最大值")
    pattern = rule.get("pattern", "{device_id}-{author}-{date}-{counter:03d}")
    try:
        parsed = list(Formatter().parse(pattern)) if isinstance(pattern, str) else None
    except ValueError:
        parsed = None
    if parsed is None:
        bad("递增规则的模板不是合法的占位符模板")
        return issues
    fields: list[str] = []
    for _literal, field_name, format_spec, _conversion in parsed:
        if not field_name:
            continue
        name = field_name.split(".", 1)[0].split("[", 1)[0]
        fields.append(name)
        if name not in INCREMENT_PLACEHOLDERS:
            bad(f"递增规则的模板含不支持的占位符：{{{name}}}")
        if name == "counter" and format_spec and not COUNTER_FORMAT_PATTERN.fullmatch(
            format_spec
        ):
            bad("递增规则的计数占位符必须写成 {counter} 或 {counter:03d} 的形态")
    if "counter" not in fields:
        bad("递增规则的模板必须包含 {counter}")
    return issues


def _validate_ocr_node(node: CanvasNode, data: dict) -> list[CanvasIssue]:
    """校验 OCR 节点。"""
    issues: list[CanvasIssue] = []
    match_mode = str(data.get("matchMode") or "not_empty")
    if match_mode not in OCR_MATCH_MODES:
        issues.append(CanvasIssue(node_id=node.id, field="matchMode", message="匹配方式不合法"))
        return issues
    expected = str(data.get("expectedText") or "")
    if match_mode in ("contains", "equals", "regex") and not expected.strip():
        issues.append(CanvasIssue(node_id=node.id, field="expectedText", message="该匹配方式下期望文本必填"))
    if match_mode == "regex" and expected.strip():
        try:
            re.compile(expected)
        except re.error as exc:
            issues.append(
                CanvasIssue(node_id=node.id, field="expectedText", message=f"正则不可编译：{exc}")
            )
    timeout = _to_number(data.get("timeoutSeconds"), 10.0)
    poll = _to_number(data.get("pollIntervalSeconds"), 0.5)
    if timeout < 0 or timeout > MAX_SECONDS:
        issues.append(CanvasIssue(node_id=node.id, field="timeoutSeconds", message="超时需在 0 到 3600 秒之间"))
    if poll < 0.1:
        issues.append(CanvasIssue(node_id=node.id, field="pollIntervalSeconds", message="轮询间隔不能小于 0.1 秒"))
    return issues


def _step_from_node(node: CanvasNode, index: int) -> dict:
    """把一个动作节点转换成工作流步骤。

    Args:
        node: 动作节点。
        index: 链路序号，从 1 开始。

    Returns:
        工作流步骤字典，只包含该动作用的字段。
    """
    data = node.data or {}
    step: dict[str, Any] = {"id": f"step_{index}", "action": node.type}
    wait_seconds = _to_number(data.get("waitSeconds"), 1.0)
    if node.type == "wait":
        step["view_id"] = "main"
        step["anchor_id"] = None
        step["wait_seconds"] = wait_seconds
        return step
    step["anchor_id"] = str(data.get("anchorId") or "")
    step["view_id"] = str(data.get("viewId") or "main")
    step["requires_confirmation"] = bool(data.get("requiresConfirmation", False))
    step["wait_seconds"] = wait_seconds
    if node.type == "type":
        step["value"] = str(data.get("value") or "")
        step["input_mode"] = str(data.get("inputMode") or "free")
        rule = data.get("incrementRule")
        if step["input_mode"] == "incrementing" and isinstance(rule, dict):
            step["increment_rule"] = dict(rule)
    elif node.type == "hotkey":
        step["value"] = str(data.get("value") or "")
    elif node.type == "ocr":
        step["match_mode"] = str(data.get("matchMode") or "not_empty")
        expected = data.get("expectedText")
        step["expected_text"] = str(expected) if expected not in (None, "") else None
        step["expected_candidates"] = [
            str(item) for item in (data.get("expectedCandidates") or [])
        ]
        step["timeout_seconds"] = _to_number(data.get("timeoutSeconds"), 10.0)
        step["poll_interval_seconds"] = _to_number(data.get("pollIntervalSeconds"), 0.5)
    return step


def _to_number(value: Any, default: float) -> float:
    """把画布里的数值转成 float，无法转换时取默认值。"""
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _now_text() -> str:
    """返回当前 UTC ISO 时间文本。

    Returns:
        当前时间文本。
    """
    return datetime.now(timezone.utc).isoformat()


class SmartAccessCanvasService:
    """画布编排的校验与保存服务。"""

    def __init__(
        self,
        template_repository: SmartAccessRepository,
        device_repository: SmartAccessDeviceRepository,
    ) -> None:
        """初始化服务。

        Args:
            template_repository: 模板仓储。
            device_repository: SmartAccess 设备仓储。
        """
        self._templates = template_repository
        self._devices = device_repository

    def validate(self, device_id: str, graph: CanvasGraph) -> CanvasValidationResponse:
        """按设备已发布的锚点配置校验画布。

        Args:
            device_id: 设备 ID。
            graph: 画布。

        Returns:
            校验结果；设备不存在时视为一条问题。
        """
        device = self._devices.get_device(device_id)
        if device is None:
            return CanvasValidationResponse(
                ok=False,
                issues=[
                    CanvasIssue(message="SmartAccess 设备不存在，请先在站端发布设备")
                ],
            )
        return validate_graph(graph, device)

    def save(self, payload: CanvasSaveRequest, author: str) -> dict:
        """校验画布、转换成工作流并保存为云端模板版本。

        Args:
            payload: 保存请求。
            author: 创建人。

        Returns:
            入库后的模板记录。

        Raises:
            HTTPException: 标识不合法（400）、校验不通过（422）或版本已存在（409）。
        """
        if (
            not TEMPLATE_ID_PATTERN.fullmatch(payload.template_id)
            or payload.template_id in RESERVED_TEMPLATE_IDS
        ):
            raise HTTPException(
                status_code=400,
                detail="模板 ID 只能为中文、字母、数字、-、_，长度 2 到 64，且不能是保留字 new",
            )
        if (
            not TEMPLATE_VERSION_PATTERN.fullmatch(payload.template_version)
            or payload.template_version in {".", ".."}
            or payload.template_version.endswith(".")
        ):
            raise HTTPException(
                status_code=400,
                detail="模板版本只能为字母、数字、.、-、_，长度 1 到 32，且不能是 . 或 ..、不能以 . 结尾",
            )
        if (payload.graph.device_id or "") != payload.device_id:
            raise HTTPException(
                status_code=400,
                detail="画布 JSON 的 device_id 与请求的 device_id 不一致",
            )
        result = self.validate(payload.device_id, payload.graph)
        if not result.ok:
            raise HTTPException(
                status_code=422,
                detail=[issue.model_dump() for issue in result.issues],
            )
        device = self._devices.get_device(payload.device_id) or {}
        workflow = graph_to_workflow(
            payload.graph,
            template_id=payload.template_id,
            template_version=payload.template_version,
            author=author,
        )
        now = _now_text()
        record = {
            "template_id": payload.template_id,
            "template_version": payload.template_version,
            "workflow_id": payload.template_id,
            "name": payload.name.strip() or payload.template_id,
            "description": "",
            "anchor_profile": payload.device_id,
            "source_device_id": str(device.get("node_id") or ""),
            "source": "web",
            "status": "published",
            "step_count": len(workflow["steps"]),
            "workflow": workflow,
            "published_by": author,
            "created_by": author,
            "published_at": now,
            "updated_at": now,
            "layout": payload.graph.model_dump(mode="json"),
            "remark": payload.remark.strip(),
            "anchors_revision": str(device.get("anchors_revision") or ""),
        }
        try:
            return self._templates.insert_template(record)
        except SmartAccessTemplateVersionExists as exc:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "该模板版本已存在，云端模板的版本不可覆盖",
                    "next_version": next_version(payload.template_version),
                },
            ) from exc

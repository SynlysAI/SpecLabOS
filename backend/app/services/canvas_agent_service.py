"""画布 Agent 编排服务：基于自然语言与当前画布上下文生成标准工作流画布 JSON。"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Callable

import requests

from app.core.config import get_settings
from app.schemas.canvas_agent import (
    CanvasAgentComposeRequest,
    CanvasAgentComposeResponse,
    StepSummaryItem,
)

LOGGER = logging.getLogger(__name__)

LAYOUT_GAP = 340
LAYOUT_Y = 200
MAX_WAIT_SECONDS = 86400
LLM_TIMEOUT_SECONDS = 90.0

DEVICE_CANVAS_FORMAT = "device-canvas/v1"
MULTI_STATION_FORMAT = "multi-station-canvas/v1"
SMARTACCESS_FORMAT = "sa-canvas/v1"

VALID_AGV_ACTIONS = {"deliver", "pickup", "dropoff"}
VALID_AGV_OWNERS = {"source_station", "target_station", "shared"}
VALID_TIMEOUT_POLICIES = {"fail", "skip", "manual"}
VALID_SA_ACTIONS = {"click", "double_click", "right_click", "type", "hotkey", "press_enter", "ocr", "wait"}
VALID_OCR_MATCH_MODES = {"contains", "equals", "regex", "not_empty"}

_THINK_TAG_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_CODE_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*\})\s*```", re.DOTALL | re.IGNORECASE)


def extract_json_payload(raw_text: str) -> dict[str, Any]:
    """从大模型返回文本中稳健提取顶层 JSON 对象。

    Args:
        raw_text: 大模型原始输出文本，可能包含思考标签或 Markdown 代码块。

    Returns:
        解析后的字典对象。

    Raises:
        ValueError: 无法从文本中解析出合法 JSON 对象时抛出。
    """
    cleaned = _THINK_TAG_RE.sub("", str(raw_text or "")).strip()
    if not cleaned:
        raise ValueError("大模型返回内容为空")

    fence_match = _CODE_FENCE_RE.search(cleaned)
    candidates = [fence_match.group(1).strip()] if fence_match else []
    candidates.append(cleaned)

    first_brace = cleaned.find("{")
    last_brace = cleaned.rfind("}")
    if first_brace != -1 and last_brace > first_brace:
        candidates.append(cleaned[first_brace : last_brace + 1])

    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed

    raise ValueError("大模型未返回有效的 JSON 格式，请重试或换一种描述")


def _schema_defaults(schema: dict[str, Any] | None) -> dict[str, Any]:
    """提取 JSON Schema 中声明的字段默认值。

    Args:
        schema: JSON Schema 字典。

    Returns:
        字段默认值字典。
    """
    defaults: dict[str, Any] = {}
    properties = (schema or {}).get("properties")
    if not isinstance(properties, dict):
        return defaults
    for key, definition in properties.items():
        if isinstance(definition, dict) and "default" in definition:
            defaults[key] = definition["default"]
    return defaults


def _summarize_current_graph(current_graph: dict[str, Any] | None) -> list[dict[str, Any]]:
    """提取当前画布已有动作节点，压缩后供多轮增量修改参考。

    Args:
        current_graph: 当前画布 JSON。

    Returns:
        精简后的动作节点列表。
    """
    if not isinstance(current_graph, dict):
        return []
    nodes = current_graph.get("nodes") or []
    result: list[dict[str, Any]] = []
    for node in nodes:
        if not isinstance(node, dict):
            continue
        node_type = node.get("type")
        if node_type in ("start", "end"):
            continue
        result.append(
            {
                "id": node.get("id"),
                "type": node_type,
                "data": node.get("data") or {},
            }
        )
    return result


def _compact_device_context(context: dict[str, Any]) -> dict[str, Any]:
    """把单设备能力目录压缩成适合放入提示词的结构。

    Args:
        context: 前端传入的单设备上下文。

    Returns:
        精简后的设备能力摘要。
    """
    catalog = context.get("catalog") or {}
    actions = []
    for action in catalog.get("actions") or []:
        if not isinstance(action, dict):
            continue
        actions.append(
            {
                "action_key": action.get("action_key"),
                "name": action.get("name"),
                "description": action.get("description") or "",
                "parameter_schema": action.get("parameter_schema") or {},
            }
        )
    task_types = []
    for task_type in catalog.get("task_types") or []:
        if not isinstance(task_type, dict):
            continue
        task_types.append(
            {
                "task_type": task_type.get("task_type"),
                "name": task_type.get("name"),
                "params_schema": task_type.get("params_schema") or {},
            }
        )
    return {
        "device_key": context.get("device_key") or catalog.get("device_key") or "",
        "standard": bool(catalog.get("standard")),
        "supported_actions": catalog.get("supported_actions") or [],
        "task_types": task_types,
        "actions": actions,
    }


def _compact_multi_station_context(context: dict[str, Any]) -> dict[str, Any]:
    """把多工站上下文压缩成适合放入提示词的结构。

    Args:
        context: 前端传入的多工站上下文。

    Returns:
        精简后的工站群与设备工站列表。
    """
    group = context.get("group") or None
    devices = []
    for device in context.get("devices") or []:
        if not isinstance(device, dict):
            continue
        devices.append(
            {
                "key": device.get("key"),
                "name": device.get("name") or device.get("key"),
                "kind": device.get("kind") or "api",
                "stationName": device.get("stationName") or "",
                "category": device.get("category") or "",
                "location": device.get("location") or "",
            }
        )
    group_info = None
    if isinstance(group, dict):
        group_info = {
            "group_id": group.get("group_id"),
            "name": group.get("name"),
            "default_agv_serial": group.get("default_agv_serial") or "",
            "default_timeout_seconds": group.get("default_timeout_seconds") or 1800,
        }
    return {"group": group_info, "stations": devices}


def _compact_smartaccess_context(context: dict[str, Any]) -> dict[str, Any]:
    """把 SmartAccess 设备的视图与锚点信息压缩成提示词摘要。

    Args:
        context: 前端传入的 SmartAccess 上下文。

    Returns:
        精简后的设备与锚点列表。
    """
    anchors_cfg = context.get("anchors") or {}
    views_out: list[dict[str, Any]] = []
    raw_views = anchors_cfg.get("views")
    if isinstance(raw_views, list) and raw_views:
        for view in raw_views:
            if not isinstance(view, dict):
                continue
            view_id = str(view.get("view_id") or "main")
            anchor_ids = [
                {
                    "id": item.get("id"),
                    "label": item.get("label") or item.get("name") or item.get("id"),
                }
                for item in (view.get("anchors") or [])
                if isinstance(item, dict) and item.get("id")
            ]
            views_out.append({"view_id": view_id, "anchors": anchor_ids})
    elif isinstance(anchors_cfg.get("anchors"), list):
        anchor_ids = [
            {
                "id": item.get("id"),
                "label": item.get("label") or item.get("name") or item.get("id"),
            }
            for item in anchors_cfg.get("anchors")
            if isinstance(item, dict) and item.get("id")
        ]
        views_out.append({"view_id": "main", "anchors": anchor_ids})

    return {
        "device_id": context.get("device_id") or "",
        "device_name": context.get("device_name") or "",
        "views": views_out,
    }


def build_system_prompt(
    canvas_type: str,
    context: dict[str, Any],
    current_graph: dict[str, Any] | None = None,
) -> str:
    """构造面向指定画布类型的系统提示词。

    Args:
        canvas_type: 画布类型（device / multi_station / smartaccess）。
        context: 画布上下文数据。
        current_graph: 当前画布 JSON，用于多轮增量修改。

    Returns:
        完整的系统提示词文本。
    """
    current_steps = _summarize_current_graph(current_graph)
    common_rules = (
        "你是 SpecLabOS 实验室自动化工作流编排助手。\n"
        "请根据用户的中文描述，结合当前画布的可用资源与已有步骤，生成或修改单链顺序工作流。\n"
        "你必须只返回一个合法的 JSON 对象，不要输出任何额外解释、不要用 Markdown 代码块包裹。\n"
        "JSON 顶层格式：\n"
        '{"reply": "简明中文说明本次生成或修改了什么", "steps": [ ... ]}\n'
        "规则：\n"
        "1. 如果用户是在要求新建、追加、删除或修改流程，必须返回完整的最新 steps 数组（按执行顺序排列）。\n"
        "2. 如果用户只是咨询或信息严重不足无法编排，可将 steps 设为 null，并在 reply 中说明需要补充什么。\n"
        "3. 所有引用到的设备、能力、工站、锚点必须严格来自下面提供的可用清单，严禁编造不存在的标识。\n"
    )

    if canvas_type == "device":
        compact = _compact_device_context(context)
        spec = (
            "当前画布类型：单设备工作流（API 设备）。\n"
            "steps 中每个元素只能是以下两种之一：\n"
            '- 能力节点：{"type": "capability", "actionKey": "来自 actions 的 action_key", '
            '"displayName": "步骤中文名", "params": { ... }, "description": "可选说明"}\n'
            '  - 若 standard=true 且 actionKey 以 .task_create 结尾，params 中必须包含 "task_type"（来自 task_types）和 "params"（任务参数对象）。\n'
            '- 等待节点：{"type": "wait", "waitSeconds": 正数秒数}\n'
            "参数引用：需要用到链上靠前步骤的结果时，写成 ${步骤ID.字段路径}，"
            "例如第一个步骤返回的任务 ID 写作 ${step-1.task_id}；步骤 ID 按顺序依次为 step-1、step-2…\n"
            f"当前设备能力目录：\n{json.dumps(compact, ensure_ascii=False)}\n"
        )
    elif canvas_type == "multi_station":
        compact = _compact_multi_station_context(context)
        spec = (
            "当前画布类型：多工站调度父图（单链顺序执行）。\n"
            "steps 中每个元素只能是以下五种之一：\n"
            '- 设备工站：{"type": "station", "deviceKey": "来自 stations 的 key", "displayName": "可选显示名"}\n'
            '- AGV 转运：{"type": "agv", "displayName": "AGV 转运", "agvAction": "deliver|pickup|dropoff", '
            '"owner": "source_station|target_station|shared", "sampleId": "可选", "carrierId": "可选"}\n'
            "  - 注意：AGV 转运默认自动以链上紧邻的前一个设备工站/仓库为起点，后一个设备工站/仓库为终点。\n"
            "  - 调度系统不支持 return_home，agvAction 请使用 deliver（默认）、pickup 或 dropoff。\n"
            "  - 若起点是仓库，仓库不自带小车，owner 请设为 shared 或 target_station。\n"
            '- 仓库：{"type": "warehouse", "displayName": "如 原料仓 / 成品仓", "description": "可选"}\n'
            '- 等待：{"type": "wait", "waitSeconds": 正数秒数}\n'
            '- 人工确认：{"type": "confirm", "title": "确认事项标题", "description": "可选说明"}\n'
            f"当前工站群与可用工站：\n{json.dumps(compact, ensure_ascii=False)}\n"
        )
    else:
        compact = _compact_smartaccess_context(context)
        spec = (
            "当前画布类型：SmartAccess 桌面自动化工作流。\n"
            "steps 中每个元素只能是以下八种之一：\n"
            '- 单击：{"type": "click", "viewId": "视图ID，默认 main", "anchorId": "来自 anchors 的 id", "waitSeconds": 1}\n'
            '- 双击：{"type": "double_click", "viewId": "main", "anchorId": "锚点id", "waitSeconds": 1}\n'
            '- 右键单击：{"type": "right_click", "viewId": "main", "anchorId": "锚点id", "waitSeconds": 1}\n'
            '- 输入：{"type": "type", "viewId": "main", "anchorId": "锚点id", "value": "要输入的文本", "inputMode": "free|incrementing", "waitSeconds": 1}\n'
            '- 快捷键：{"type": "hotkey", "viewId": "main", "anchorId": "锚点id", "value": "如 ctrl+v", "waitSeconds": 1}\n'
            '- 回车：{"type": "press_enter", "viewId": "main", "anchorId": "锚点id", "waitSeconds": 1}\n'
            '- OCR 识别：{"type": "ocr", "viewId": "main", "anchorId": "锚点id", "matchMode": "contains|equals|regex|not_empty", "expectedText": "期望文字", "timeoutSeconds": 10}\n'
            '- 等待：{"type": "wait", "waitSeconds": 正数秒数}\n'
            f"当前设备与可用锚点：\n{json.dumps(compact, ensure_ascii=False)}\n"
        )

    current_section = (
        f"当前画布已有步骤（供增量修改参考；若为空表示新建）：\n"
        f"{json.dumps(current_steps, ensure_ascii=False)}\n"
    )
    return f"{common_rules}\n{spec}\n{current_section}"


def _build_chain_graph(
    format_name: str,
    device_field: str,
    device_value: str,
    action_nodes: list[dict[str, Any]],
) -> dict[str, Any]:
    """把动作节点列表组装为带起止节点、连线和自动排布坐标的标准画布 JSON。

    Args:
        format_name: 画布格式标识。
        device_field: 设备标识字段名（device_key / name / device_id）。
        device_value: 设备标识字段值。
        action_nodes: 已校验规范化的动作节点列表。

    Returns:
        标准画布 JSON 字典。
    """
    nodes: list[dict[str, Any]] = [
        {"id": "start", "type": "start", "position": {"x": 0, "y": LAYOUT_Y}}
    ]
    edges: list[dict[str, Any]] = []
    prev_id = "start"

    for index, action_node in enumerate(action_nodes, start=1):
        node_id = action_node["id"]
        nodes.append(
            {
                "id": node_id,
                "type": action_node["type"],
                "position": {"x": index * LAYOUT_GAP, "y": LAYOUT_Y},
                "data": action_node["data"],
            }
        )
        edges.append({"id": f"e-{prev_id}-{node_id}", "source": prev_id, "target": node_id})
        prev_id = node_id

    end_x = (len(action_nodes) + 1) * LAYOUT_GAP
    nodes.append({"id": "end", "type": "end", "position": {"x": end_x, "y": LAYOUT_Y}})
    edges.append({"id": f"e-{prev_id}-end", "source": prev_id, "target": "end"})

    return {
        "format": format_name,
        device_field: device_value,
        "nodes": nodes,
        "edges": edges,
    }


def _normalize_wait_seconds(value: Any, default: float = 10) -> float:
    """规范化等待时长，确保落在合法正数范围内。

    Args:
        value: 原始等待时长。
        default: 兜底默认值。

    Returns:
        合法的等待秒数。
    """
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return default
    if seconds <= 0:
        return default
    return min(seconds, float(MAX_WAIT_SECONDS))


def _build_device_graph(
    steps: list[dict[str, Any]],
    context: dict[str, Any],
) -> tuple[dict[str, Any], list[StepSummaryItem], list[str]]:
    """根据步骤列表构建单设备画布 JSON。

    Args:
        steps: 大模型生成的步骤列表。
        context: 单设备上下文（含 device_key 与 catalog）。

    Returns:
        (graph, steps_summary, warnings) 三元组。
    """
    catalog = context.get("catalog") or {}
    device_key = str(context.get("device_key") or catalog.get("device_key") or "")
    standard = bool(catalog.get("standard"))
    actions_by_key = {
        str(item.get("action_key")): item
        for item in (catalog.get("actions") or [])
        if isinstance(item, dict) and item.get("action_key")
    }
    task_types_by_key = {
        str(item.get("task_type")): item
        for item in (catalog.get("task_types") or [])
        if isinstance(item, dict) and item.get("task_type")
    }

    action_nodes: list[dict[str, Any]] = []
    summaries: list[StepSummaryItem] = []
    warnings: list[str] = []

    for step in steps:
        if not isinstance(step, dict):
            continue
        step_type = str(step.get("type") or "").strip()
        node_id = f"step-{len(action_nodes) + 1}"

        if step_type == "wait":
            seconds = _normalize_wait_seconds(step.get("waitSeconds") or step.get("wait_seconds"), default=10)
            action_nodes.append({"id": node_id, "type": "wait", "data": {"waitSeconds": seconds}})
            summaries.append(StepSummaryItem(id=node_id, type="wait", title="等待", detail=f"{seconds:g} 秒"))
            continue

        if step_type != "capability":
            warnings.append(f"已忽略不支持的节点类型：{step_type or '空'}")
            continue

        action_key = str(step.get("actionKey") or step.get("action_key") or "").strip()
        action_def = actions_by_key.get(action_key)
        if not action_def:
            warnings.append(f"步骤 {node_id} 的能力「{action_key or '未指定'}」不在当前设备能力目录中，已留空待手动选择")
            action_key = ""

        raw_params = step.get("params") if isinstance(step.get("params"), dict) else {}
        if standard and action_key.endswith(".task_create"):
            task_type_key = str(raw_params.get("task_type") or step.get("taskType") or "").strip()
            task_def = task_types_by_key.get(task_type_key)
            inner_defaults = _schema_defaults(task_def.get("params_schema") if task_def else None)
            inner_params = raw_params.get("params") if isinstance(raw_params.get("params"), dict) else {}
            params = {
                "task_type": task_type_key,
                "params": {**inner_defaults, **inner_params},
                "auto_start": raw_params.get("auto_start", True),
                "wait_until_done": raw_params.get("wait_until_done", True),
                "poll_interval_seconds": raw_params.get("poll_interval_seconds", 5),
                "timeout_seconds": raw_params.get("timeout_seconds", 3600),
                "stop_on_timeout": raw_params.get("stop_on_timeout", True),
            }
            default_name = (task_def or {}).get("name") or task_type_key or (action_def or {}).get("name") or "下发任务"
        else:
            defaults = _schema_defaults(action_def.get("parameter_schema") if action_def else None)
            params = {**defaults, **raw_params}
            default_name = (action_def or {}).get("name") or action_key or "设备能力"

        display_name = str(step.get("displayName") or step.get("display_name") or default_name).strip()
        data = {
            "deviceKey": device_key,
            "actionKey": action_key,
            "displayName": display_name,
            "params": params,
            "description": str(step.get("description") or "").strip(),
        }
        action_nodes.append({"id": node_id, "type": "capability", "data": data})
        summaries.append(
            StepSummaryItem(
                id=node_id,
                type="capability",
                title=display_name,
                detail=action_key or "待选择能力",
            )
        )

    graph = _build_chain_graph(DEVICE_CANVAS_FORMAT, "device_key", device_key, action_nodes)
    return graph, summaries, warnings


def _match_station_device(step: dict[str, Any], devices: list[dict[str, Any]]) -> dict[str, Any] | None:
    """在可用工站列表中匹配步骤指定的设备工站。

    Args:
        step: 大模型生成的工站步骤。
        devices: 当前可用工站/设备列表。

    Returns:
        匹配到的设备字典，未匹配到返回 None。
    """
    candidates = [
        str(step.get("deviceKey") or step.get("device_key") or "").strip(),
        str(step.get("stationName") or step.get("station_name") or "").strip(),
        str(step.get("displayName") or step.get("display_name") or step.get("name") or "").strip(),
    ]
    lowered = [item.lower() for item in candidates if item]
    if not lowered:
        return None

    for device in devices:
        keys = [
            str(device.get("key") or "").lower(),
            str(device.get("name") or "").lower(),
            str(device.get("stationName") or "").lower(),
        ]
        if any(cand in keys for cand in lowered):
            return device

    for device in devices:
        keys = [
            str(device.get("key") or "").lower(),
            str(device.get("name") or "").lower(),
            str(device.get("stationName") or "").lower(),
        ]
        if any(cand and any(cand in key for key in keys if key) for cand in lowered):
            return device

    return None


def _build_multi_station_graph(
    steps: list[dict[str, Any]],
    context: dict[str, Any],
) -> tuple[dict[str, Any], list[StepSummaryItem], list[str]]:
    """根据步骤列表构建多工站调度父图 JSON。

    Args:
        steps: 大模型生成的步骤列表。
        context: 多工站上下文（含 group 与 devices）。

    Returns:
        (graph, steps_summary, warnings) 三元组。
    """
    group = context.get("group") if isinstance(context.get("group"), dict) else None
    devices = [item for item in (context.get("devices") or []) if isinstance(item, dict)]
    default_owner = "shared" if (group and group.get("default_agv_serial")) else "source_station"
    default_timeout = int((group or {}).get("default_timeout_seconds") or 1800)

    action_nodes: list[dict[str, Any]] = []
    summaries: list[StepSummaryItem] = []
    warnings: list[str] = []

    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            continue
        step_type = str(step.get("type") or "").strip()
        node_id = f"step-{len(action_nodes) + 1}"
        prev_type = action_nodes[-1]["type"] if action_nodes else "start"
        next_step = next((item for item in steps[index + 1 :] if isinstance(item, dict)), {})
        next_type = str(next_step.get("type") or "").strip()

        if step_type == "station":
            matched = _match_station_device(step, devices)
            if matched:
                display_name = str(step.get("displayName") or matched.get("name") or matched.get("key")).strip()
                data = {
                    "deviceKey": str(matched.get("key") or ""),
                    "deviceKind": str(matched.get("kind") or "api"),
                    "deviceName": str(matched.get("name") or matched.get("key") or ""),
                    "stationName": str(matched.get("stationName") or ""),
                    "displayName": display_name,
                }
            else:
                raw_name = str(
                    step.get("displayName") or step.get("deviceKey") or step.get("name") or "未匹配工站"
                ).strip()
                warnings.append(f"步骤 {node_id} 的工站「{raw_name}」不在当前可用工站中，已留空待手动选择")
                data = {
                    "deviceKey": "",
                    "deviceKind": "api",
                    "deviceName": "",
                    "stationName": "",
                    "displayName": raw_name,
                }
            action_nodes.append({"id": node_id, "type": "station", "data": data})
            summaries.append(
                StepSummaryItem(
                    id=node_id,
                    type="station",
                    title=data["displayName"] or "设备工站",
                    detail=data["deviceKey"] or "待选择工站",
                )
            )
        elif step_type == "agv":
            agv_action = str(step.get("agvAction") or step.get("agv_action") or "deliver").strip()
            if agv_action not in VALID_AGV_ACTIONS:
                warnings.append(f"步骤 {node_id} 的 AGV 动作「{agv_action}」不受支持，已自动改为 deliver")
                agv_action = "deliver"
            owner = str(step.get("owner") or default_owner).strip()
            if owner not in VALID_AGV_OWNERS:
                owner = default_owner
            # 仓库不自带小车：紧邻仓库那一侧的归属要换到另一侧工站或公共 AGV
            if owner == "source_station" and prev_type == "warehouse":
                owner = "target_station"
                warnings.append(f"步骤 {node_id} 的 AGV 紧邻仓库，归属已改为「终点工站自带」")
            elif owner == "target_station" and next_type == "warehouse":
                owner = "source_station"
                warnings.append(f"步骤 {node_id} 的 AGV 紧邻仓库，归属已改为「起点工站自带」")
            on_timeout = str(step.get("onTimeout") or "fail").strip()
            if on_timeout not in VALID_TIMEOUT_POLICIES:
                on_timeout = "fail"
            display_name = str(step.get("displayName") or "AGV 转运").strip()
            data = {
                "displayName": display_name,
                "agvAction": agv_action,
                "owner": owner,
                "timeoutSeconds": int(_normalize_wait_seconds(step.get("timeoutSeconds"), default=default_timeout)),
                "onTimeout": on_timeout,
            }
            for opt_key in ("sampleId", "carrierId", "sourceStationId", "targetStationId"):
                if step.get(opt_key):
                    data[opt_key] = str(step[opt_key]).strip()
            action_nodes.append({"id": node_id, "type": "agv", "data": data})
            summaries.append(StepSummaryItem(id=node_id, type="agv", title=display_name, detail=agv_action))
        elif step_type == "warehouse":
            display_name = str(step.get("displayName") or "仓库").strip()
            data = {
                "displayName": display_name,
                "description": str(step.get("description") or "").strip(),
            }
            action_nodes.append({"id": node_id, "type": "warehouse", "data": data})
            summaries.append(StepSummaryItem(id=node_id, type="warehouse", title=display_name, detail="仓库"))
        elif step_type == "wait":
            seconds = _normalize_wait_seconds(step.get("waitSeconds") or step.get("wait_seconds"), default=30)
            action_nodes.append({"id": node_id, "type": "wait", "data": {"waitSeconds": seconds}})
            summaries.append(StepSummaryItem(id=node_id, type="wait", title="等待", detail=f"{seconds:g} 秒"))
        elif step_type == "confirm":
            title = str(step.get("title") or step.get("displayName") or "人工确认").strip()
            data = {
                "title": title,
                "description": str(step.get("description") or "").strip(),
            }
            action_nodes.append({"id": node_id, "type": "confirm", "data": data})
            summaries.append(StepSummaryItem(id=node_id, type="confirm", title=title, detail="人工确认"))
        else:
            warnings.append(f"已忽略不支持的多工站节点类型：{step_type or '空'}")

    graph = _build_chain_graph(MULTI_STATION_FORMAT, "name", "", action_nodes)
    return graph, summaries, warnings


def _collect_sa_anchors(anchors_cfg: dict[str, Any] | None) -> dict[str, set[str]]:
    """收集 SmartAccess 设备各视图下的合法锚点 ID 集合。

    Args:
        anchors_cfg: 设备锚点配置。

    Returns:
        视图 ID 到锚点 ID 集合的映射。
    """
    mapping: dict[str, set[str]] = {}
    if not isinstance(anchors_cfg, dict):
        return mapping
    views = anchors_cfg.get("views")
    if isinstance(views, list) and views:
        for view in views:
            if not isinstance(view, dict):
                continue
            view_id = str(view.get("view_id") or "main")
            mapping[view_id] = {
                str(item.get("id"))
                for item in (view.get("anchors") or [])
                if isinstance(item, dict) and item.get("id")
            }
    elif isinstance(anchors_cfg.get("anchors"), list):
        mapping["main"] = {
            str(item.get("id"))
            for item in anchors_cfg.get("anchors")
            if isinstance(item, dict) and item.get("id")
        }
    return mapping


def _build_smartaccess_graph(
    steps: list[dict[str, Any]],
    context: dict[str, Any],
) -> tuple[dict[str, Any], list[StepSummaryItem], list[str]]:
    """根据步骤列表构建 SmartAccess 画布 JSON。

    Args:
        steps: 大模型生成的步骤列表。
        context: SmartAccess 上下文（含 device_id 与 anchors）。

    Returns:
        (graph, steps_summary, warnings) 三元组。
    """
    device_id = str(context.get("device_id") or "")
    anchors_by_view = _collect_sa_anchors(context.get("anchors"))
    action_nodes: list[dict[str, Any]] = []
    summaries: list[StepSummaryItem] = []
    warnings: list[str] = []

    for step in steps:
        if not isinstance(step, dict):
            continue
        step_type = str(step.get("type") or "").strip()
        if step_type not in VALID_SA_ACTIONS:
            warnings.append(f"已忽略不支持的 SmartAccess 动作：{step_type or '空'}")
            continue

        node_id = f"n{len(action_nodes) + 1}"
        wait_seconds = _normalize_wait_seconds(step.get("waitSeconds") or step.get("wait_seconds"), default=1)
        data: dict[str, Any] = {
            "waitSeconds": wait_seconds,
            "requiresConfirmation": bool(step.get("requiresConfirmation", False)),
        }

        if step_type == "wait":
            action_nodes.append({"id": node_id, "type": "wait", "data": data})
            summaries.append(StepSummaryItem(id=node_id, type="wait", title="等待", detail=f"{wait_seconds:g} 秒"))
            continue

        view_id = str(step.get("viewId") or step.get("view_id") or "main").strip() or "main"
        anchor_id = str(step.get("anchorId") or step.get("anchor_id") or "").strip()
        if anchors_by_view and anchor_id and anchor_id not in anchors_by_view.get(view_id, set()):
            warnings.append(f"步骤 {node_id} 的锚点「{anchor_id}」不在视图「{view_id}」中，请手动确认")

        data["viewId"] = view_id
        if anchor_id:
            data["anchorId"] = anchor_id

        detail_parts = [step_type]
        if step_type == "type":
            input_mode = str(step.get("inputMode") or "free").strip()
            data["inputMode"] = input_mode if input_mode in ("free", "incrementing") else "free"
            data["value"] = str(step.get("value") or "")
            if data["value"]:
                detail_parts.append(data["value"])
        elif step_type == "hotkey":
            data["value"] = str(step.get("value") or "")
            if data["value"]:
                detail_parts.append(data["value"])
        elif step_type == "ocr":
            match_mode = str(step.get("matchMode") or "not_empty").strip()
            data["matchMode"] = match_mode if match_mode in VALID_OCR_MATCH_MODES else "not_empty"
            data["expectedText"] = str(step.get("expectedText") or "")
            data["timeoutSeconds"] = _normalize_wait_seconds(step.get("timeoutSeconds"), default=10)
            data["pollIntervalSeconds"] = _normalize_wait_seconds(step.get("pollIntervalSeconds"), default=0.5)
            if data["expectedText"]:
                detail_parts.append(data["expectedText"])

        action_nodes.append({"id": node_id, "type": step_type, "data": data})
        summaries.append(
            StepSummaryItem(
                id=node_id,
                type=step_type,
                title=anchor_id or step_type,
                detail=" · ".join(detail_parts),
            )
        )

    graph = _build_chain_graph(SMARTACCESS_FORMAT, "device_id", device_id, action_nodes)
    return graph, summaries, warnings


def build_graph_from_steps(
    canvas_type: str,
    steps: list[dict[str, Any]],
    context: dict[str, Any],
) -> tuple[dict[str, Any], list[StepSummaryItem], list[str]]:
    """按画布类型将步骤列表构建为标准画布 JSON。

    Args:
        canvas_type: 画布类型（device / multi_station / smartaccess）。
        steps: 大模型生成的步骤列表。
        context: 画布上下文数据。

    Returns:
        (graph, steps_summary, warnings) 三元组。
    """
    if canvas_type == "device":
        return _build_device_graph(steps, context)
    if canvas_type == "multi_station":
        return _build_multi_station_graph(steps, context)
    return _build_smartaccess_graph(steps, context)


def _call_llm_completion(messages: list[dict[str, str]]) -> str:
    """调用全局配置的 OpenAI 兼容大模型接口并返回回复文本。

    Args:
        messages: 符合 OpenAI Chat Completions 格式的消息列表。

    Returns:
        大模型返回的文本内容。

    Raises:
        RuntimeError: 配置缺失或接口调用失败时抛出。
    """
    llm = get_settings().llm
    if not llm.base_url or not llm.model:
        raise RuntimeError("未配置大模型接口（config.yaml 中的 llm.base_url / llm.model）")

    url = f"{llm.base_url.rstrip('/')}/chat/completions"
    headers = {"Content-Type": "application/json"}
    if llm.api_key:
        headers["Authorization"] = f"Bearer {llm.api_key}"

    body = {
        "model": llm.model,
        "messages": messages,
        "temperature": 0.2,
    }
    try:
        response = requests.post(url, headers=headers, json=body, timeout=LLM_TIMEOUT_SECONDS)
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as exc:
        LOGGER.warning("画布 Agent 调用大模型失败: %s", exc)
        raise RuntimeError(f"大模型接口调用失败：{exc}") from exc

    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError("大模型未返回任何候选结果")
    content = (choices[0].get("message") or {}).get("content") or ""
    return str(content)


class CanvasAgentService:
    """画布 Agent 编排服务。"""

    def __init__(self, llm_caller: Callable[[list[dict[str, str]]], str] | None = None) -> None:
        """初始化服务。

        Args:
            llm_caller: 可选的大模型调用函数，便于单元测试注入。
        """
        self._llm_caller = llm_caller or _call_llm_completion

    def compose(self, request: CanvasAgentComposeRequest) -> CanvasAgentComposeResponse:
        """根据多轮对话与当前画布上下文生成工作流画布。

        Args:
            request: 编排请求。

        Returns:
            包含自然语言回复、画布 JSON、步骤摘要与提示的响应对象。
        """
        system_prompt = build_system_prompt(
            request.canvas_type,
            request.context,
            request.current_graph,
        )
        llm_messages = [{"role": "system", "content": system_prompt}]
        for item in request.messages:
            llm_messages.append({"role": item.role, "content": item.content})

        raw_output = self._llm_caller(llm_messages)
        payload = extract_json_payload(raw_output)
        reply = str(payload.get("reply") or "已为你生成工作流方案。").strip()
        steps = payload.get("steps")

        if steps is None:
            return CanvasAgentComposeResponse(reply=reply, graph=None, steps_summary=[], warnings=[])
        if not isinstance(steps, list):
            raise ValueError("大模型返回的 steps 字段不是数组")

        graph, summaries, warnings = build_graph_from_steps(
            request.canvas_type,
            steps,
            request.context,
        )
        return CanvasAgentComposeResponse(
            reply=reply,
            graph=graph,
            steps_summary=summaries,
            warnings=warnings,
        )

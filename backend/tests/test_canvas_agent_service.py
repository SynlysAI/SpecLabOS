"""画布 Agent 编排服务测试：大模型 JSON 解析、图构建与校验。"""

import json

import pytest

from app.schemas.canvas_agent import AgentChatMessage, CanvasAgentComposeRequest
from app.services.canvas_agent_service import (
    CanvasAgentService,
    build_graph_from_steps,
    build_system_prompt,
    extract_json_payload,
)

DEVICE_CATALOG = {
    "device_key": "nmr_2278",
    "name": "核磁共振波谱仪",
    "standard": True,
    "supported_actions": ["task.start", "task.stop"],
    "actions": [
        {
            "action_key": "nmr.task_create",
            "name": "下发任务",
            "parameter_schema": {
                "type": "object",
                "properties": {"task_type": {"type": "string"}},
                "required": ["task_type"],
            },
        },
        {
            "action_key": "nmr.task_stop",
            "name": "停止任务",
            "parameter_schema": {
                "type": "object",
                "properties": {"task_id": {"type": "string"}, "reason": {"type": "string", "default": "manual"}},
            },
        },
    ],
    "task_types": [
        {
            "task_type": "nmr_1h",
            "name": "氢谱",
            "params_schema": {
                "type": "object",
                "properties": {
                    "scan_count": {"type": "integer", "default": 16},
                    "solvent": {"type": "string"},
                },
            },
        }
    ],
}

MS_CONTEXT = {
    "group": {"group_id": "g1", "name": "合成群", "default_agv_serial": "AGV-01", "default_timeout_seconds": 600},
    "devices": [
        {"key": "nmr_2278", "name": "nmr_2278", "kind": "api", "stationName": "核磁", "category": "分析"},
        {"key": "pi_2278", "name": "pi_2278", "kind": "api", "stationName": "PI合成", "category": "合成"},
    ],
}

SA_CONTEXT = {
    "device_id": "sa-1",
    "anchors": {
        "views": [
            {"view_id": "main", "anchors": [{"id": "btn_start", "label": "开始"}, {"id": "input_sample"}]},
            {"view_id": "dialog", "anchors": [{"id": "ok_btn"}]},
        ]
    },
}


class FakeLlm:
    """按预设返回文本的假大模型，并记录收到的消息。"""

    def __init__(self, reply_text: str) -> None:
        """保存预设回复。

        Args:
            reply_text: 调用时返回的文本。
        """
        self.reply_text = reply_text
        self.calls: list[list[dict]] = []

    def __call__(self, messages: list[dict]) -> str:
        """记录消息并返回预设文本。

        Args:
            messages: 对话消息列表。

        Returns:
            预设回复文本。
        """
        self.calls.append(messages)
        return self.reply_text


def _chain_ids(graph: dict) -> list[str]:
    """按连线顺序返回从开始到结束的节点 ID。"""
    by_source = {edge["source"]: edge["target"] for edge in graph["edges"]}
    ids = ["start"]
    while ids[-1] != "end":
        ids.append(by_source[ids[-1]])
    return ids


# ---------- JSON 解析 ----------


def test_extract_json_payload_handles_plain_and_fenced() -> None:
    """纯 JSON 与 Markdown 代码块包裹的 JSON 都能解析。"""
    assert extract_json_payload('{"reply": "ok", "steps": []}')["reply"] == "ok"
    fenced = '说明文字\n```json\n{"reply": "好", "steps": [1]}\n```\n结尾'
    assert extract_json_payload(fenced)["steps"] == [1]


def test_extract_json_payload_strips_think_tags() -> None:
    """推理模型带 <think> 标签时也能取出 JSON。"""
    raw = '<think>让我想想</think>\n{"reply": "done", "steps": null}'
    assert extract_json_payload(raw)["steps"] is None


def test_extract_json_payload_rejects_garbage() -> None:
    """解析不出 JSON 对象时抛 ValueError。"""
    with pytest.raises(ValueError):
        extract_json_payload("抱歉，我无法生成")


# ---------- 单设备画布 ----------


def test_build_device_graph_task_and_wait() -> None:
    """标准设备的任务节点带任务类型与默认参数，等待节点时长被规范化。"""
    graph, summary, warnings = build_graph_from_steps(
        "device",
        [
            {
                "type": "capability",
                "actionKey": "nmr.task_create",
                "displayName": "测氢谱",
                "params": {"task_type": "nmr_1h", "params": {"solvent": "CDCl3"}},
            },
            {"type": "wait", "waitSeconds": "abc"},
        ],
        {"device_key": "nmr_2278", "catalog": DEVICE_CATALOG},
    )

    assert graph["format"] == "device-canvas/v1"
    assert graph["device_key"] == "nmr_2278"
    assert _chain_ids(graph) == ["start", "step-1", "step-2", "end"]
    task = graph["nodes"][1]["data"]
    assert task["deviceKey"] == "nmr_2278"
    assert task["actionKey"] == "nmr.task_create"
    assert task["displayName"] == "测氢谱"
    assert task["params"]["task_type"] == "nmr_1h"
    # 任务参数 = 任务类型默认值 + 大模型给出的值
    assert task["params"]["params"] == {"scan_count": 16, "solvent": "CDCl3"}
    assert task["params"]["wait_until_done"] is True
    # 非法等待时长回退到默认 10 秒
    assert graph["nodes"][2]["data"] == {"waitSeconds": 10}
    assert [item.id for item in summary] == ["step-1", "step-2"]
    assert warnings == []
    # 节点按链路顺序从左到右排布
    assert [node["position"]["x"] for node in graph["nodes"]] == [0, 340, 680, 1020]


def test_build_device_graph_unknown_action_left_blank() -> None:
    """能力不在目录里时留空并给出提示，普通能力的参数补上 Schema 默认值。"""
    graph, _summary, warnings = build_graph_from_steps(
        "device",
        [
            {"type": "capability", "actionKey": "nmr.not_exist", "params": {}},
            {"type": "capability", "actionKey": "nmr.task_stop", "params": {"task_id": "t-1"}},
            {"type": "bogus"},
        ],
        {"device_key": "nmr_2278", "catalog": DEVICE_CATALOG},
    )

    nodes = graph["nodes"]
    assert nodes[1]["data"]["actionKey"] == ""
    assert nodes[2]["data"]["params"] == {"task_id": "t-1", "reason": "manual"}
    assert nodes[2]["data"]["displayName"] == "停止任务"
    # 不支持的类型被丢弃，链路仍然闭合
    assert _chain_ids(graph) == ["start", "step-1", "step-2", "end"]
    assert any("不在当前设备能力目录" in text for text in warnings)
    assert any("不支持的节点类型" in text for text in warnings)


# ---------- 多工站父图 ----------


def test_build_multi_station_graph_matches_devices_and_normalizes_agv() -> None:
    """工站按名称模糊匹配，AGV 的非法动作被改回 deliver 并沿用工站群默认值。"""
    graph, summary, warnings = build_graph_from_steps(
        "multi_station",
        [
            {"type": "station", "displayName": "核磁"},
            {"type": "agv", "agvAction": "return_home"},
            {"type": "station", "deviceKey": "pi_2278"},
            {"type": "wait", "waitSeconds": 60},
            {"type": "confirm", "title": "确认取样"},
            {"type": "warehouse", "displayName": "成品仓"},
        ],
        MS_CONTEXT,
    )

    assert graph["format"] == "multi-station-canvas/v1"
    assert graph["name"] == ""
    assert _chain_ids(graph) == ["start", "step-1", "step-2", "step-3", "step-4", "step-5", "step-6", "end"]
    station = graph["nodes"][1]["data"]
    assert station["deviceKey"] == "nmr_2278"
    assert station["stationName"] == "核磁"
    assert station["displayName"] == "核磁"
    agv = graph["nodes"][2]["data"]
    assert agv["agvAction"] == "deliver"
    assert agv["owner"] == "shared"
    assert agv["timeoutSeconds"] == 600
    assert agv["onTimeout"] == "fail"
    assert graph["nodes"][3]["data"]["deviceKey"] == "pi_2278"
    assert graph["nodes"][4]["data"] == {"waitSeconds": 60}
    assert graph["nodes"][5]["data"]["title"] == "确认取样"
    assert graph["nodes"][6]["type"] == "warehouse"
    assert any("不受支持" in text for text in warnings)
    assert [item.type for item in summary] == ["station", "agv", "station", "wait", "confirm", "warehouse"]


def test_build_multi_station_graph_unmatched_station() -> None:
    """工站匹配不到时留空待手动选择，并给出提示。"""
    graph, _summary, warnings = build_graph_from_steps(
        "multi_station",
        [{"type": "station", "displayName": "不存在的工站"}],
        MS_CONTEXT,
    )

    data = graph["nodes"][1]["data"]
    assert data["deviceKey"] == ""
    assert data["displayName"] == "不存在的工站"
    assert any("不在当前可用工站" in text for text in warnings)


def test_build_multi_station_graph_fixes_agv_owner_next_to_warehouse() -> None:
    """AGV 紧邻仓库时，归属不能落在仓库那一侧（仓库不自带小车）。"""
    context = {**MS_CONTEXT, "group": {**MS_CONTEXT["group"], "default_agv_serial": ""}}
    graph, _summary, warnings = build_graph_from_steps(
        "multi_station",
        [
            {"type": "warehouse", "displayName": "原料仓"},
            {"type": "agv", "owner": "source_station"},
            {"type": "station", "displayName": "核磁"},
            {"type": "agv", "owner": "target_station"},
            {"type": "warehouse", "displayName": "成品仓"},
        ],
        context,
    )

    assert graph["nodes"][2]["data"]["owner"] == "target_station"
    assert graph["nodes"][4]["data"]["owner"] == "source_station"
    assert sum("紧邻仓库" in text for text in warnings) == 2


# ---------- SmartAccess 画布 ----------


def test_build_smartaccess_graph_fields_and_anchor_check() -> None:
    """SmartAccess 各动作字段被规范化，锚点不在视图里时给出提示。"""
    graph, _summary, warnings = build_graph_from_steps(
        "smartaccess",
        [
            {"type": "click", "anchorId": "btn_start"},
            {"type": "type", "anchorId": "input_sample", "value": "样品-001"},
            {"type": "hotkey", "viewId": "dialog", "anchorId": "ok_btn", "value": "ctrl+s"},
            {
                "type": "ocr",
                "anchorId": "ghost",
                "matchMode": "weird",
                "expectedText": "成功",
                "timeoutSeconds": 5,
            },
            {"type": "wait", "waitSeconds": 2},
        ],
        SA_CONTEXT,
    )

    assert graph["format"] == "sa-canvas/v1"
    assert graph["device_id"] == "sa-1"
    assert _chain_ids(graph) == ["start", "n1", "n2", "n3", "n4", "n5", "end"]
    click = graph["nodes"][1]["data"]
    assert click["anchorId"] == "btn_start"
    assert click["viewId"] == "main"
    assert click["waitSeconds"] == 1
    assert click["requiresConfirmation"] is False
    assert graph["nodes"][2]["data"]["inputMode"] == "free"
    assert graph["nodes"][3]["data"]["value"] == "ctrl+s"
    assert graph["nodes"][3]["data"]["viewId"] == "dialog"
    ocr = graph["nodes"][4]["data"]
    assert ocr["matchMode"] == "not_empty"
    assert ocr["timeoutSeconds"] == 5
    assert graph["nodes"][5]["data"] == {"waitSeconds": 2, "requiresConfirmation": False}
    assert any("不在视图" in text for text in warnings)


# ---------- 提示词与整体编排 ----------


def test_build_system_prompt_contains_context_and_current_steps() -> None:
    """系统提示词带上画布上下文与当前已有步骤。"""
    prompt = build_system_prompt(
        "multi_station",
        MS_CONTEXT,
        {"nodes": [{"id": "start", "type": "start"}, {"id": "step-1", "type": "wait", "data": {"waitSeconds": 5}}]},
    )

    assert "多工站调度" in prompt
    assert "核磁" in prompt
    assert "step-1" in prompt
    assert "waitSeconds" in prompt


def test_compose_uses_history_and_returns_graph() -> None:
    """多轮对话时历史消息全部传给大模型，并按画布类型构建图。"""
    fake = FakeLlm(
        json.dumps(
            {
                "reply": "已把等待改成 60 秒",
                "steps": [{"type": "wait", "waitSeconds": 60}],
            },
            ensure_ascii=False,
        )
    )
    service = CanvasAgentService(llm_caller=fake)
    request = CanvasAgentComposeRequest(
        canvas_type="multi_station",
        messages=[
            AgentChatMessage(role="user", content="加一个等待"),
            AgentChatMessage(role="assistant", content="已添加 30 秒等待"),
            AgentChatMessage(role="user", content="改成 60 秒"),
        ],
        current_graph={"format": "multi-station-canvas/v1", "nodes": [], "edges": []},
        context=MS_CONTEXT,
    )

    response = service.compose(request)

    assert response.reply == "已把等待改成 60 秒"
    assert _chain_ids(response.graph) == ["start", "step-1", "end"]
    assert response.graph["nodes"][1]["data"] == {"waitSeconds": 60}
    assert [item["role"] for item in fake.calls[0]] == ["system", "user", "assistant", "user"]


def test_compose_without_steps_returns_no_graph() -> None:
    """大模型只做咨询、不给 steps 时，graph 为 None 而不是空图。"""
    fake = FakeLlm('{"reply": "请告诉我样品要经过哪些工站", "steps": null}')
    service = CanvasAgentService(llm_caller=fake)

    response = service.compose(
        CanvasAgentComposeRequest(
            canvas_type="multi_station",
            messages=[AgentChatMessage(role="user", content="帮我编一个流程")],
            context=MS_CONTEXT,
        )
    )

    assert response.graph is None
    assert response.steps_summary == []
    assert response.reply.startswith("请告诉我")


def test_compose_raises_when_steps_not_list() -> None:
    """steps 不是数组时抛 ValueError，由路由转成 502。"""
    service = CanvasAgentService(llm_caller=FakeLlm('{"reply": "x", "steps": {"a": 1}}'))

    with pytest.raises(ValueError):
        service.compose(
            CanvasAgentComposeRequest(
                canvas_type="device",
                messages=[AgentChatMessage(role="user", content="来一个")],
                context={"device_key": "nmr_2278", "catalog": DEVICE_CATALOG},
            )
        )

"""画布 Agent 编排接口的请求与响应模型。"""

from typing import Any, Literal

from pydantic import BaseModel, Field


class AgentChatMessage(BaseModel):
    """单条对话消息。"""

    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1)


class CanvasAgentComposeRequest(BaseModel):
    """画布 Agent 编排请求。"""

    canvas_type: Literal["device", "multi_station", "smartaccess"]
    messages: list[AgentChatMessage] = Field(..., min_length=1)
    current_graph: dict[str, Any] | None = None
    context: dict[str, Any] = Field(default_factory=dict)


class StepSummaryItem(BaseModel):
    """单步预览摘要。"""

    id: str
    type: str
    title: str
    detail: str = ""


class CanvasAgentComposeResponse(BaseModel):
    """画布 Agent 编排响应。"""

    reply: str
    graph: dict[str, Any] | None = None
    steps_summary: list[StepSummaryItem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

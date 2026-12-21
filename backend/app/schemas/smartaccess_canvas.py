"""SmartAccess 画布编排 Schema。"""

from typing import Any, Literal

from pydantic import BaseModel, Field

CANVAS_FORMAT = "sa-canvas/v1"

CanvasNodeType = Literal[
    "start",
    "end",
    "click",
    "double_click",
    "right_click",
    "type",
    "hotkey",
    "press_enter",
    "ocr",
    "wait",
]


class CanvasPosition(BaseModel):
    """画布节点坐标（画布像素）。"""

    x: float = 0
    y: float = 0


class CanvasNode(BaseModel):
    """画布节点；类型即动作，起止节点不带 data。"""

    id: str = Field(min_length=1)
    type: CanvasNodeType
    position: CanvasPosition = Field(default_factory=CanvasPosition)
    data: dict[str, Any] = Field(default_factory=dict)


class CanvasEdge(BaseModel):
    """画布连线。"""

    id: str = ""
    source: str = Field(min_length=1)
    target: str = Field(min_length=1)


class CanvasGraph(BaseModel):
    """画布 JSON 的持久化形状。"""

    format: Literal["sa-canvas/v1"] = CANVAS_FORMAT
    device_id: str = ""
    nodes: list[CanvasNode] = Field(default_factory=list)
    edges: list[CanvasEdge] = Field(default_factory=list)


class CanvasIssue(BaseModel):
    """一条校验问题。"""

    node_id: str = ""
    field: str = ""
    message: str


class CanvasValidationResponse(BaseModel):
    """画布校验结果。"""

    ok: bool
    issues: list[CanvasIssue] = Field(default_factory=list)
    warnings: list[CanvasIssue] = Field(default_factory=list)


class CanvasValidateRequest(BaseModel):
    """画布校验请求。"""

    device_id: str = Field(min_length=1)
    graph: CanvasGraph


class CanvasSaveRequest(BaseModel):
    """画布保存请求。"""

    template_id: str = Field(min_length=1)
    template_version: str = Field(min_length=1)
    device_id: str = Field(min_length=1)
    name: str = ""
    remark: str = ""
    # 为 True 时同版本已存在则原地覆盖；为 False 时同版本已存在返回 409
    overwrite: bool = False
    graph: CanvasGraph

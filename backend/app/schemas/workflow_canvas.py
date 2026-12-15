"""API 设备画布与工作流模板 Schema。"""

from typing import Any, Literal

from pydantic import BaseModel, Field

CANVAS_FORMAT = "device-canvas/v1"

CanvasNodeType = Literal["start", "end", "capability", "wait"]


class CanvasPosition(BaseModel):
    """画布节点坐标（画布像素）。"""

    x: float = 0
    y: float = 0


class DeviceCanvasNode(BaseModel):
    """画布节点；能力节点与等待节点带 data，起止节点不带。"""

    id: str = Field(min_length=1)
    type: CanvasNodeType
    position: CanvasPosition = Field(default_factory=CanvasPosition)
    data: dict[str, Any] = Field(default_factory=dict)


class DeviceCanvasEdge(BaseModel):
    """画布连线。"""

    id: str = ""
    source: str = Field(min_length=1)
    target: str = Field(min_length=1)


class DeviceCanvasGraph(BaseModel):
    """API 设备画布 JSON 的持久化形状。"""

    format: Literal["device-canvas/v1"] = CANVAS_FORMAT
    device_key: str = ""
    nodes: list[DeviceCanvasNode] = Field(default_factory=list)
    edges: list[DeviceCanvasEdge] = Field(default_factory=list)


class DeviceCanvasIssue(BaseModel):
    """一条校验问题。"""

    node_id: str = ""
    field: str = ""
    message: str


class DeviceCanvasValidationResponse(BaseModel):
    """画布校验结果。"""

    ok: bool
    issues: list[DeviceCanvasIssue] = Field(default_factory=list)


class DeviceCanvasValidateRequest(BaseModel):
    """画布校验请求。"""

    device_key: str = Field(min_length=1)
    graph: DeviceCanvasGraph


class DeviceCanvasSaveRequest(BaseModel):
    """画布保存请求。"""

    template_id: str = Field(min_length=1)
    template_version: str = Field(min_length=1)
    device_key: str = Field(min_length=1)
    name: str = ""
    remark: str = ""
    # 为 True 时同版本已存在则原地覆盖；为 False 时同版本已存在返回 409
    overwrite: bool = False
    graph: DeviceCanvasGraph


class WorkflowTemplateItem(BaseModel):
    """工作流模板列表项，API 模板与 SmartAccess 模板共用。"""

    access_type: str = "api"
    source: str = "web"
    template_id: str
    template_version: str
    name: str = ""
    device_key: str = ""
    source_device_id: str = ""
    step_count: int = 0
    status: str = "published"
    stale: bool = False
    remark: str = ""
    published_by: str = ""
    published_at: str = ""


class WorkflowTemplateListResponse(BaseModel):
    """工作流模板列表响应。"""

    items: list[WorkflowTemplateItem] = Field(default_factory=list)


class WorkflowTemplateDetailResponse(WorkflowTemplateItem):
    """API 模板详情。"""

    description: str = ""
    workflow: dict[str, Any] = Field(default_factory=dict)
    layout: dict[str, Any] | None = None
    runtime_input_keys: list[str] = Field(default_factory=list)


class WorkflowRunCreateRequest(BaseModel):
    """基于模板创建运行的请求。"""

    template_id: str = Field(min_length=1)
    template_version: str = Field(min_length=1)
    runtime_inputs: dict[str, str] = Field(default_factory=dict)


class WorkflowRunCreateResponse(BaseModel):
    """基于模板创建运行的响应。"""

    run_id: str
    status: str = "queued"

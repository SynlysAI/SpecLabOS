"""SmartAccess 平台集成 Schema。"""

from typing import Any

from pydantic import BaseModel, Field, model_validator


class SmartAccessTemplatePublishRequest(BaseModel):
    """SmartAccess 模板发布请求。"""

    template_id: str
    template_version: str
    workflow_id: str = ""
    name: str = ""
    description: str = ""
    anchor_profile: str = ""
    source_device_id: str = ""
    published_by: str = "smartaccess"
    workflow: dict[str, Any]


class SmartAccessTemplateItem(BaseModel):
    """SmartAccess 模板列表项。"""

    template_id: str
    template_version: str
    workflow_id: str = ""
    name: str = ""
    anchor_profile: str = ""
    source_device_id: str = ""
    source: str = "smartaccess"
    status: str = "published"
    remark: str = ""
    stale: bool = False
    step_count: int = 0
    published_by: str = ""
    published_at: str = ""
    updated_at: str = ""


class SmartAccessTemplateListResponse(BaseModel):
    """SmartAccess 模板列表响应。"""

    items: list[SmartAccessTemplateItem] = Field(default_factory=list)


class SmartAccessTemplateDetailResponse(SmartAccessTemplateItem):
    """SmartAccess 模板详情响应。"""

    description: str = ""
    layout: dict[str, Any] | None = None
    workflow: dict[str, Any] = Field(default_factory=dict)


class SmartAccessRunCreateRequest(BaseModel):
    """SmartAccess 远程运行创建请求。"""

    template_id: str
    template_version: str
    smartaccess_node_id: str = ""
    target_device_id: str = ""
    runtime_inputs: dict[str, str] = Field(default_factory=dict)
    requested_by: str = "system"

    @model_validator(mode="before")
    @classmethod
    def _support_legacy_device_id(cls, data):
        """兼容旧版调用方只传 device_id 的请求体。"""
        if isinstance(data, dict) and data.get("device_id"):
            data = dict(data)
            data.setdefault("smartaccess_node_id", data["device_id"])
            data.setdefault("target_device_id", data["device_id"])
        return data


class SmartAccessRunCreateResponse(BaseModel):
    """SmartAccess 远程运行创建响应。"""

    run_id: str
    status: str = "queued"


class SmartAccessRunEventRequest(BaseModel):
    """SmartAccess 运行事件回传请求。"""

    event_id: str
    event_type: str
    status: str = ""
    step_id: str = ""
    step_index: int | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class SmartAccessRunItem(BaseModel):
    """SmartAccess 运行列表项。"""

    run_id: str
    workflow_name: str = ""
    device_key: str = ""
    smartaccess_node_id: str = ""
    target_device_id: str = ""
    status: str = "queued"
    current_step_index: int = 0
    total_steps: int = 0
    started_at: str = "--"
    source: str = "smartaccess"
    template_source: str = "smartaccess"


class SmartAccessRunListResponse(BaseModel):
    """SmartAccess 运行列表响应。"""

    items: list[SmartAccessRunItem] = Field(default_factory=list)


class SmartAccessNodeHeartbeatRequest(BaseModel):
    """SmartAccess 执行端心跳上报请求。"""

    node_id: str
    device_info: dict[str, Any] = Field(default_factory=dict)
    heartbeat_interval_seconds: int = 30


class SmartAccessNodeRegisterRequest(BaseModel):
    """SmartAccess 执行端注册校验请求。"""

    node_id: str
    machine_fingerprint: str
    device_info: dict[str, Any] = Field(default_factory=dict)


class SmartAccessNodeItem(BaseModel):
    """SmartAccess 执行端节点列表项。"""

    node_id: str
    status: str = "offline"
    last_heartbeat_at: str = "--"
    first_seen_at: str = "--"
    seconds_since_heartbeat: float | None = None
    heartbeat_interval_seconds: int = 30
    machine_fingerprint: str = ""
    device_info: dict[str, Any] = Field(default_factory=dict)


class SmartAccessNodeListResponse(BaseModel):
    """SmartAccess 执行端节点列表响应。"""

    items: list[SmartAccessNodeItem] = Field(default_factory=list)


class SmartAccessDeviceSyncRequest(BaseModel):
    """设备接入页同步到平台的仪器档案。"""

    device_id: str
    node_id: str
    name: str = ""
    window_title: str = ""
    published_by: str = "smartaccess"
    anchors_revision: str = ""
    anchors: dict[str, Any] | None = None


class SmartAccessDeviceItem(BaseModel):
    """SmartAccess 接入设备列表项。"""

    device_id: str
    node_id: str = ""
    name: str = ""
    window_title: str = ""
    anchors_revision: str = ""
    anchors_updated_at: str = ""
    updated_at: str = ""
    published_by: str = ""
    image_url: str = ""


class SmartAccessDeviceListResponse(BaseModel):
    """SmartAccess 接入设备列表响应。"""

    items: list[SmartAccessDeviceItem] = Field(default_factory=list)


class SmartAccessDeviceDetailResponse(SmartAccessDeviceItem):
    """SmartAccess 接入设备详情响应。"""

    anchors: dict[str, Any] | None = None
    # 视图 ID 到校准截图访问地址的映射，画布据此叠加显示锚点位置
    view_images: dict[str, str] = Field(default_factory=dict)


class SmartAccessDeviceImageResponse(BaseModel):
    """SmartAccess 执行端设备图片上传响应。"""

    source_device_id: str
    image_url: str = ""
    updated_at: str = ""
    sha256: str = ""


class SmartAccessViewImageResponse(BaseModel):
    """SmartAccess 执行端视图截图上传响应。"""

    device_id: str
    view_id: str
    image_url: str = ""
    anchors_revision: str = ""
    updated_at: str = ""
    sha256: str = ""

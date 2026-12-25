"""设备相关 Schema。"""

from pydantic import BaseModel, Field, field_validator


class DeviceStatusSnapshot(BaseModel):
    """设备状态快照。"""

    state: str = "idle"
    message: str = ""
    # 最近一次真实状态探测的时间;没有探测记录时为「暂无」
    updated_at: str = "暂无"
    # 执行端真实心跳时间;SmartAccess 设备用,没有心跳时为「暂无」
    last_heartbeat_at: str = "暂无"
    # SmartAccess 客户端版本号;旧客户端没上报时为「暂无」
    smartaccess_version: str = "暂无"
    # 执行端主机名;没有时为「暂无」
    node_hostname: str = "暂无"


class DeviceItem(BaseModel):
    """设备列表项。"""

    key: str
    name: str
    category: str
    device_type: str
    enabled: bool = True
    sim_mode: bool = True
    location: str = ""
    image_url: str | None = None
    connection: dict = Field(default_factory=dict)
    adapter_type: str = ""
    published_by: str = ""
    status_snapshot: DeviceStatusSnapshot = Field(default_factory=DeviceStatusSnapshot)
    permission: str = "read"


class DeviceListResponse(BaseModel):
    """设备列表响应。"""

    items: list[DeviceItem] = Field(default_factory=list)


class DeviceActionField(BaseModel):
    """设备动作字段定义。"""

    name: str
    type: str = "string"
    required: bool = False
    description: str = ""


class DeviceActionItem(BaseModel):
    """设备动作列表项。"""

    action_key: str
    name: str
    description: str
    step_mode: str = "single_step"
    parameter_schema: list[DeviceActionField] = Field(default_factory=list)


class DeviceActionListResponse(BaseModel):
    """设备动作列表响应。"""

    items: list[DeviceActionItem] = Field(default_factory=list)


class DeviceTaskRunRequest(BaseModel):
    """同步执行一个设备任务的请求。"""

    task_type: str = Field(min_length=1)
    params: dict = Field(default_factory=dict)
    timeout_seconds: float = Field(default=60, ge=1, le=600)

    @field_validator("task_type")
    @classmethod
    def _validate_task_type(cls, value: str) -> str:
        """去除首尾空白并校验任务类型不能为空。

        Args:
            value: 请求传入的任务类型。

        Returns:
            去掉首尾空白后的任务类型。

        Raises:
            ValueError: 去掉空白后为空。
        """
        stripped = value.strip()
        if not stripped:
            raise ValueError("任务类型不能为空")
        return stripped

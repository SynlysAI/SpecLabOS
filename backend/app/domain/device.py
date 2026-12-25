"""设备资源领域模型。"""

from datetime import datetime

from pydantic import BaseModel, Field


class DeviceResource(BaseModel):
    """设备资源，替代现有 BaseDevice。

    设备不等于 IP，也不等于执行端电脑。
    一个设备可以有多种能力，通过 DeviceCapability 声明。
    """

    device_id: str
    name: str
    category: str
    device_type: str = ""
    location: str = ""
    enabled: bool = True
    sim_mode: bool = True
    connection: dict = Field(default_factory=dict)

    # 四维状态
    connection_status: str = "unknown"
    execution_status: str = "idle"
    data_status: str = "unknown"
    maintenance_status: str = "available"

    capabilities: list[str] = Field(default_factory=list)
    adapter_type: str | None = None
    # 设备图片访问地址;为空时由配置或设备类型兜底解析
    image_url: str = ""
    # 发布人;SmartAccess 接入设备为执行端点击发布的登录用户名
    published_by: str = ""
    status_sources: list[str] = Field(default_factory=list)
    # 最近一次真实状态探测完成的时间;没探测过就保持 None
    status_updated_at: datetime | None = None
    status_message: str = ""
    # 执行端上报的真实心跳时间文本(已转 UTC+8);SmartAccess 设备用,没有心跳时为空
    last_heartbeat_at: str = ""
    # SmartAccess 客户端版本号(执行端心跳 device_info.app_version);没有时为空
    smartaccess_version: str = ""
    # 执行端主机名(执行端心跳 device_info.hostname);没有时为空
    node_hostname: str = ""
    # 设备列表里的排序值，越小越靠前；由设备网关给出的设备带这个值
    display_order: int | None = None

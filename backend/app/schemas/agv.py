"""AGV 接口的请求模型。"""

from pydantic import BaseModel, Field


class AgvTransportRunRequest(BaseModel):
    """下发一次 AGV 转运的请求。"""

    # 工站群标识
    group_id: str = Field(min_length=1)
    # 起点工站的设备标识，取料时必填
    source_station: str = ""
    # 终点工站的设备标识，放料时必填
    target_station: str = ""
    # deliver 取料并送达、pickup 仅取料、dropoff 仅放料
    action: str = "deliver"
    # AGV 归属：source_station、target_station 或 shared
    owner: str = "source_station"
    # 样品编号
    sample_id: str = ""
    # 载具编号
    carrier_id: str = ""
    # 最长等待秒数，不填取工站群的默认值
    timeout_seconds: int | None = Field(default=None, ge=1, le=604800)
    # 发起方给的关联信息，如父图运行号与节点 ID
    ref: dict = Field(default_factory=dict)
    # 合并进每个子任务的厂商扩展参数
    vendor_params: dict = Field(default_factory=dict)

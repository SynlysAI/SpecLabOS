"""标准接口设备的通用能力声明。

按 SLS-PR-01 接入的设备共用这一组能力，能力键是 {vendor}.{action}，
对应关系见 SLS-PR-01 附录 7.1。
"""

from app.adapters.standard_api_config import STANDARD_ACTIONS
from app.domain.capability import DeviceCapability

TASK_ID_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "task_id": {
            "type": "string",
            "description": "设备侧任务 ID，可引用前序步骤的结果",
        },
    },
    "required": ["task_id"],
}

TASK_CREATE_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "task_type": {"type": "string", "description": "任务类型，取值见设备任务类型清单"},
        "params": {"type": "object", "description": "任务参数，须符合该任务类型的参数定义"},
        "auto_start": {"type": "boolean", "default": True, "description": "创建后是否立即启动"},
        "method_id": {"type": "string", "description": "设备端方法模板 ID，可不填"},
        "remark": {"type": "string", "description": "备注，如实验名称、样品编号"},
        "wait_until_done": {
            "type": "boolean",
            "default": True,
            "description": "等到任务完成再继续后续步骤",
        },
        "poll_interval_seconds": {
            "type": "number",
            "default": 5,
            "minimum": 1,
            "description": "查询任务状态的间隔（秒）",
        },
        "timeout_seconds": {
            "type": "number",
            "default": 3600,
            "minimum": 1,
            "maximum": 604800,
            "description": "最长等待时间（秒）",
        },
        "stop_on_timeout": {
            "type": "boolean",
            "default": True,
            "description": "等待超时后是否停止设备上的任务",
        },
    },
    "required": ["task_type"],
}

_CAPABILITY_META: tuple[tuple[str, str, str, dict], ...] = (
    ("task_create", "下发任务", "创建设备侧任务，可等待其完成", TASK_CREATE_SCHEMA),
    ("task_start", "启动任务", "启动已创建但未启动的设备侧任务", TASK_ID_SCHEMA),
    ("task_pause", "暂停任务", "暂停正在执行的设备侧任务", TASK_ID_SCHEMA),
    ("task_resume", "继续任务", "恢复已暂停的设备侧任务", TASK_ID_SCHEMA),
    ("task_stop", "停止任务", "终止设备侧任务", TASK_ID_SCHEMA),
    ("task_status", "查询任务状态", "查询设备侧任务的状态与进度", TASK_ID_SCHEMA),
    ("task_results", "获取任务结果", "获取已完成任务的结构化结果", TASK_ID_SCHEMA),
    ("task_files", "获取任务文件", "获取任务结果文件清单", TASK_ID_SCHEMA),
    ("device_status", "查询设备状态", "查询设备的实时工作状态", {"type": "object", "properties": {}}),
)


def standard_capability_definitions(vendor: str, category: str) -> list[DeviceCapability]:
    """生成一台标准接口设备的全部能力声明。

    Args:
        vendor: 厂商标识，作为能力键前缀。
        category: 设备分类，能力归到这个分类下。

    Returns:
        与 STANDARD_ACTIONS 一一对应的能力声明。
    """
    return [
        DeviceCapability(
            capability_key=f"{vendor}.{action}",
            device_category=category,
            name=name,
            description=description,
            step_mode="auto",
            parameter_schema=dict(schema),
            result_schema={"type": "object"},
        )
        for action, name, description, schema in _CAPABILITY_META
    ]


def standard_capability_keys(vendor: str) -> list[str]:
    """返回一台标准接口设备的全部能力键。

    Args:
        vendor: 厂商标识。

    Returns:
        能力键列表，顺序同 STANDARD_ACTIONS。
    """
    return [f"{vendor}.{action}" for action in STANDARD_ACTIONS]

"""API 设备画布校验、转换与保存测试。"""

import copy

import pytest
from fastapi import HTTPException

from app.repositories.workflow_template_repository import WorkflowTemplateRepository
from app.schemas.workflow_canvas import DeviceCanvasGraph, DeviceCanvasSaveRequest
from app.services.workflow_canvas_service import (
    WorkflowCanvasService,
    graph_to_workflow,
    validate_graph,
)

LEGACY_CATALOG = {
    "device_key": "dev-1",
    "name": "设备一",
    "standard": False,
    "adapter_type": "local",
    "actions": [
        {
            "action_key": "dev.start",
            "name": "启动",
            "description": "",
            "step_mode": "auto",
            "parameter_schema": {
                "type": "object",
                "properties": {
                    "batch_id": {"type": "number"},
                    "sample": {"type": "string"},
                },
                "required": ["batch_id"],
            },
        },
        {
            "action_key": "dev.status",
            "name": "查询状态",
            "description": "",
            "step_mode": "auto",
            "parameter_schema": {
                "type": "object",
                "properties": {"batch_id": {"type": "number"}},
            },
        },
    ],
    "task_types": [],
    "supported_actions": [],
    "info_available": True,
    "revision": "sha256:legacy-1",
}

STANDARD_CATALOG = {
    "device_key": "std-1",
    "name": "标准设备",
    "standard": True,
    "adapter_type": "standard_api",
    "actions": [
        {
            "action_key": "std.task_create",
            "name": "下发任务",
            "description": "",
            "step_mode": "auto",
            "parameter_schema": {
                "type": "object",
                "properties": {"task_type": {"type": "string"}},
                "required": ["task_type"],
            },
        },
        {
            "action_key": "std.task_status",
            "name": "查询任务状态",
            "description": "",
            "step_mode": "auto",
            "parameter_schema": {
                "type": "object",
                "properties": {"task_id": {"type": "string"}},
                "required": ["task_id"],
            },
        },
    ],
    "task_types": [
        {
            "task_type": "acquire",
            "name": "采集",
            "params_schema": {
                "type": "object",
                "properties": {
                    "sample_name": {"type": "string"},
                    "scans": {"type": "integer", "minimum": 1},
                },
                "required": ["sample_name"],
            },
            "result_schema": {},
        }
    ],
    "supported_actions": ["task.create", "task.stop"],
    "info_available": True,
    "revision": "sha256:std-1",
}

CATALOGS = {"dev-1": LEGACY_CATALOG, "std-1": STANDARD_CATALOG}

_EDGES = [
    {"id": "e1", "source": "start", "target": "step-1"},
    {"id": "e2", "source": "step-1", "target": "step-2"},
    {"id": "e3", "source": "step-2", "target": "end"},
]


def _node(node_id: str, node_type: str, **data) -> dict:
    """构造画布节点。

    Args:
        node_id: 节点 ID。
        node_type: 节点类型。
        data: 节点数据，能力节点与等待节点的差异化字段。

    Returns:
        画布节点字典。
    """
    node = {"id": node_id, "type": node_type, "position": {"x": 0, "y": 0}}
    if data:
        node["data"] = data
    return node


def _graph(device_key: str, nodes: list[dict], edges: list[dict]) -> DeviceCanvasGraph:
    """构造画布。

    Args:
        device_key: 设备标识。
        nodes: 节点列表。
        edges: 连线列表。

    Returns:
        画布。
    """
    return DeviceCanvasGraph.model_validate(
        {"device_key": device_key, "nodes": nodes, "edges": edges}
    )


def _legacy_graph(**overrides) -> DeviceCanvasGraph:
    """构造历史设备画布：启动后等待 5 秒。

    Args:
        overrides: 覆盖能力节点默认数据的键值。

    Returns:
        历史设备画布。
    """
    data = {
        "deviceKey": "dev-1",
        "actionKey": "dev.start",
        "displayName": "启动",
        "params": {"batch_id": 1},
    }
    data.update(overrides)
    return _graph(
        "dev-1",
        [_node("start", "start"), _node("step-1", "capability", **data), _node("step-2", "wait", waitSeconds=5), _node("end", "end")],
        _EDGES,
    )


def _task_graph(**task_params) -> DeviceCanvasGraph:
    """构造标准设备画布：下发采集任务后用引用查询状态。

    Args:
        task_params: 覆盖任务节点参数默认值的键值。

    Returns:
        标准设备画布。
    """
    params = {"task_type": "acquire", "params": {"sample_name": "{input}", "scans": 32}}
    params.update(task_params)
    return _graph(
        "std-1",
        [
            _node("start", "start"),
            _node("step-1", "capability", deviceKey="std-1", actionKey="std.task_create", displayName="采集", params=params),
            _node("step-2", "capability", deviceKey="std-1", actionKey="std.task_status", displayName="查询任务状态", params={"task_id": "${step-1.task_id}"}),
            _node("end", "end"),
        ],
        _EDGES,
    )


def _service(fake_database, catalogs=None) -> WorkflowCanvasService:
    """构造使用固定能力目录的服务。

    Args:
        fake_database: 测试用 Mongo 数据库。
        catalogs: 能力目录映射；缺省用 CATALOGS。

    Returns:
        画布服务。
    """
    source = CATALOGS if catalogs is None else catalogs
    return WorkflowCanvasService(
        WorkflowTemplateRepository(fake_database),
        catalog_builder=lambda key: copy.deepcopy(source.get(key)),
    )


def _payload(graph: DeviceCanvasGraph, template_id: str = "tpl_demo", version: str = "1.0.0", name: str = "演示流程") -> DeviceCanvasSaveRequest:
    """构造保存请求。

    Args:
        graph: 画布。
        template_id: 模板 ID。
        version: 模板版本。
        name: 模板名称。

    Returns:
        保存请求。
    """
    return DeviceCanvasSaveRequest(
        template_id=template_id,
        template_version=version,
        device_key=graph.device_key,
        name=name,
        graph=graph,
    )


def test_legacy_canvas_passes_validation() -> None:
    """历史设备的合法画布通过校验。"""
    assert validate_graph(_legacy_graph(), LEGACY_CATALOG).ok is True


def test_missing_required_param_is_reported() -> None:
    """历史设备必填参数缺失时指出节点和参数。"""
    result = validate_graph(_legacy_graph(params={}), LEGACY_CATALOG)

    assert result.ok is False
    assert result.issues[0].node_id == "step-1"
    assert result.issues[0].field == "params.batch_id"


def test_legacy_params_are_not_type_checked() -> None:
    """历史设备只查必填，不做类型严查，保证现有用法不受影响。"""
    graph = _legacy_graph(params={"batch_id": "不是数字"})

    assert validate_graph(graph, LEGACY_CATALOG).ok is True


def test_action_outside_catalog_is_reported() -> None:
    """动作已不在设备能力目录里时指出节点。"""
    result = validate_graph(_legacy_graph(actionKey="dev.removed"), LEGACY_CATALOG)

    assert result.ok is False
    assert result.issues[0].field == "actionKey"
    assert "设备能力可能已更新" in result.issues[0].message


def test_reference_to_earlier_step_is_accepted_and_later_step_is_rejected() -> None:
    """引用靠前的步骤通过，引用靠后的步骤被指出。"""
    nodes = [
        _node("start", "start"),
        _node("step-1", "capability", deviceKey="dev-1", actionKey="dev.start", params={"batch_id": "${step-2.batch_id}"}),
        _node("step-2", "capability", deviceKey="dev-1", actionKey="dev.status", params={"batch_id": 2}),
        _node("end", "end"),
    ]
    result = validate_graph(_graph("dev-1", nodes, _EDGES), LEGACY_CATALOG)

    assert result.ok is False
    assert result.issues[0].node_id == "step-1"
    assert "靠前" in result.issues[0].message

    nodes[1]["data"]["params"] = {"batch_id": 1}
    nodes[2]["data"]["params"] = {"batch_id": "${step-1.result.batch_id}"}
    assert validate_graph(_graph("dev-1", nodes, _EDGES), LEGACY_CATALOG).ok is True


def test_malformed_reference_is_reported() -> None:
    """引用少了字段名时保存就被拦下。"""
    result = validate_graph(
        _legacy_graph(params={"batch_id": 1, "sample": "${step-1}"}),
        LEGACY_CATALOG,
    )

    assert result.ok is False
    assert "写法不正确" in result.issues[0].message


def test_wait_seconds_range_is_checked() -> None:
    """等待时长要在 0 到 86400 秒之间。"""

    def graph_with_wait(wait_seconds) -> DeviceCanvasGraph:
        return _graph(
            "dev-1",
            [
                _node("start", "start"),
                _node("step-1", "capability", deviceKey="dev-1", actionKey="dev.start", params={"batch_id": 1}),
                _node("step-2", "wait", waitSeconds=wait_seconds),
                _node("end", "end"),
            ],
            _EDGES,
        )

    assert validate_graph(graph_with_wait(0), LEGACY_CATALOG).issues[0].field == "waitSeconds"
    assert validate_graph(graph_with_wait(86401), LEGACY_CATALOG).ok is False
    assert validate_graph(graph_with_wait(86400), LEGACY_CATALOG).ok is True


def test_task_type_outside_catalog_is_reported() -> None:
    """任务类型不在设备的任务类型清单里时指出。"""
    result = validate_graph(_task_graph(task_type="nope"), STANDARD_CATALOG)

    assert result.ok is False
    assert "不在设备的任务类型清单里" in result.issues[0].message


def test_task_params_are_validated_against_task_type_schema() -> None:
    """任务参数按该任务类型的参数定义做完整校验。"""
    result = validate_graph(_task_graph(params={"scans": 0}), STANDARD_CATALOG)

    fields = [issue.field for issue in result.issues]
    assert result.ok is False
    assert "params.params" in fields
    assert "params.params.scans" in fields


def test_unavailable_device_info_skips_task_type_check() -> None:
    """设备信息取不到时没法按任务类型校验，不误报。"""
    catalog = copy.deepcopy(STANDARD_CATALOG)
    catalog["info_available"] = False
    catalog["task_types"] = []

    assert validate_graph(_task_graph(), catalog).ok is True


def test_wait_settings_range_is_checked() -> None:
    """轮询间隔与最长等待超出范围时指出。"""
    result = validate_graph(_task_graph(poll_interval_seconds=0, timeout_seconds=0), STANDARD_CATALOG)

    fields = [issue.field for issue in result.issues]
    assert "params.poll_interval_seconds" in fields
    assert "params.timeout_seconds" in fields


def test_wait_first_node_keeps_device_key() -> None:
    """第一个节点是等待节点时，步骤仍然带着设备标识。"""
    graph = _graph(
        "dev-1",
        [
            _node("start", "start"),
            _node("step-1", "wait", waitSeconds=2),
            _node("step-2", "capability", deviceKey="dev-1", actionKey="dev.start", params={"batch_id": 1}),
            _node("end", "end"),
        ],
        _EDGES,
    )

    workflow = graph_to_workflow(graph, template_id="tpl_demo", author="tester")

    assert workflow["steps"][0] == {
        "step_id": "step-1",
        "device_key": "dev-1",
        "action_key": "system.wait",
        "display_name": "等待",
        "params": {"wait_seconds": 2.0},
        "confirm_params": {},
    }


def test_graph_to_workflow_shapes_steps() -> None:
    """转换结果符合 SLS-TL-01 的工作流形状，步骤说明写进参数。"""
    workflow = graph_to_workflow(_legacy_graph(description="按方案执行"), template_id="tpl_demo", author="tester")

    assert workflow["name"] == "tpl_demo"
    assert workflow["device_key"] == "dev-1"
    assert workflow["created_by"] == "tester"
    assert workflow["source"] == "template"
    assert [step["step_id"] for step in workflow["steps"]] == ["step-1", "step-2"]
    assert workflow["steps"][0]["params"] == {"batch_id": 1, "description": "按方案执行"}
    assert workflow["steps"][0]["display_name"] == "启动"
    assert workflow["steps"][1]["action_key"] == "system.wait"


def test_node_without_params_is_reported_not_crash() -> None:
    """节点没有参数时按缺必填报告，不抛异常。"""
    graph = _graph(
        "dev-1",
        [_node("start", "start"), _node("step-1", "capability", deviceKey="dev-1", actionKey="dev.start"), _node("end", "end")],
        [
            {"id": "e1", "source": "start", "target": "step-1"},
            {"id": "e2", "source": "step-1", "target": "end"},
        ],
    )

    result = validate_graph(graph, LEGACY_CATALOG)

    assert result.ok is False
    assert result.issues[0].field == "params.batch_id"


def test_unknown_device_fails_validation(fake_database) -> None:
    """设备不存在时校验直接返回问题。"""
    result = _service(fake_database).validate("no-such-device", _legacy_graph())

    assert result.ok is False
    assert "设备不存在" in result.issues[0].message


def test_save_creates_versioned_template_records(fake_database) -> None:
    """保存得到带画布布局与能力目录版本的模板记录，新版本不覆盖旧版本。"""
    service = _service(fake_database)

    first = service.save(_payload(_legacy_graph()), author="zhangsan")
    second = service.save(_payload(_legacy_graph(), version="1.0.1"), author="zhangsan")

    assert first["layout"]["format"] == "device-canvas/v1"
    assert first["step_count"] == 2
    assert first["name"] == "演示流程"
    assert first["access_type"] == "api"
    assert first["source"] == "web"
    assert first["catalog_revision"] == "sha256:legacy-1"
    assert first["workflow"]["source"] == "template"
    assert second["template_version"] == "1.0.1"
    versions = sorted(item["template_version"] for item in service.list_templates())
    assert versions == ["1.0.0", "1.0.1"]


def test_save_rejects_duplicate_version_with_next_version(fake_database) -> None:
    """同版本已存在时返回 409 并给出建议版本。"""
    service = _service(fake_database)
    service.save(_payload(_legacy_graph()), author="zhangsan")

    with pytest.raises(HTTPException) as exc_info:
        service.save(_payload(_legacy_graph()), author="zhangsan")

    assert exc_info.value.status_code == 409
    assert exc_info.value.detail["next_version"] == "1.0.1"


def test_save_overwrite_replaces_existing_version(fake_database) -> None:
    """overwrite 为 True 时同版本原地覆盖：仍只有一条记录，内容更新，首次发布信息保留。"""
    service = _service(fake_database)
    first = service.save(_payload(_legacy_graph()), author="zhangsan")

    overwritten = service.save(
        _payload(_legacy_graph(), name="改名流程").model_copy(update={"overwrite": True}),
        author="lisi",
    )

    assert overwritten["name"] == "改名流程"
    assert overwritten["published_by"] == "zhangsan"
    assert overwritten["published_at"] == first["published_at"]
    assert [item["template_version"] for item in service.list_templates()] == ["1.0.0"]


def test_save_overwrite_missing_version_inserts_new_record(fake_database) -> None:
    """overwrite 为 True 但该版本不存在时按新版本落库。"""
    service = _service(fake_database)

    saved = service.save(
        _payload(_legacy_graph()).model_copy(update={"overwrite": True}),
        author="zhangsan",
    )

    assert saved["template_version"] == "1.0.0"
    assert service.get_template("tpl_demo", "1.0.0") is not None


@pytest.mark.parametrize(
    "template_id, version",
    [("new", "1.0.0"), ("a b", "1.0.0"), ("ab", "1.0."), ("ab", "..")],
)
def test_save_rejects_invalid_identity(fake_database, template_id, version) -> None:
    """模板 ID 与版本不合法时返回 400。"""
    with pytest.raises(HTTPException) as exc_info:
        _service(fake_database).save(_payload(_legacy_graph(), template_id=template_id, version=version), author="zhangsan")

    assert exc_info.value.status_code == 400


def test_save_rejects_device_key_mismatch(fake_database) -> None:
    """画布里的设备与请求里的设备不一致时返回 400。"""
    payload = DeviceCanvasSaveRequest(
        template_id="tpl_demo",
        template_version="1.0.0",
        device_key="other-device",
        graph=_legacy_graph(),
    )

    with pytest.raises(HTTPException) as exc_info:
        _service(fake_database).save(payload, author="zhangsan")

    assert exc_info.value.status_code == 400
    assert "不一致" in exc_info.value.detail


def test_save_rejects_failing_canvas(fake_database) -> None:
    """校验不通过时返回 422，带上每条问题。"""
    with pytest.raises(HTTPException) as exc_info:
        _service(fake_database).save(_payload(_legacy_graph(params={})), author="zhangsan")

    assert exc_info.value.status_code == 422
    assert exc_info.value.detail[0]["field"] == "params.batch_id"


def test_get_template_adds_runtime_input_keys_and_stale(fake_database) -> None:
    """模板详情带上运行时输入的键；能力目录版本变了就标待复核。"""
    service = _service(fake_database)
    service.save(_payload(_task_graph(), template_id="tpl_task"), author="zhangsan")

    template = service.get_template("tpl_task", "1.0.0")
    assert template["runtime_input_keys"] == ["step-1.params.params.sample_name"]
    assert template["stale"] is False

    changed = {
        "dev-1": LEGACY_CATALOG,
        "std-1": {**STANDARD_CATALOG, "revision": "sha256:std-2"},
    }
    moved = _service(fake_database, catalogs=changed)

    assert moved.get_template("tpl_task", "1.0.0")["stale"] is True


def test_assert_dispatchable_blocks_changed_template(fake_database) -> None:
    """能力没变时放行；能力变了或设备没了，下发被拦下。"""
    service = _service(fake_database)
    service.save(_payload(_legacy_graph()), author="zhangsan")
    template = service.get_template("tpl_demo", "1.0.0")

    service.assert_dispatchable(template)

    shrunk = {
        "dev-1": {
            **LEGACY_CATALOG,
            "actions": [LEGACY_CATALOG["actions"][1]],
            "revision": "sha256:legacy-2",
        }
    }
    with pytest.raises(HTTPException) as exc_info:
        _service(fake_database, catalogs=shrunk).assert_dispatchable(template)
    assert exc_info.value.status_code == 409
    assert "设备能力已变化" in exc_info.value.detail["message"]

    with pytest.raises(HTTPException) as exc_info:
        _service(fake_database, catalogs={}).assert_dispatchable(template)
    assert exc_info.value.status_code == 404


def test_list_and_delete_templates(fake_database) -> None:
    """列表可按关键字过滤，删除只影响指定版本。"""
    service = _service(fake_database)
    service.save(_payload(_legacy_graph()), author="zhangsan")
    service.save(_payload(_legacy_graph(), template_id="tpl_nmr", name="NMR 流程"), author="zhangsan")

    assert sorted(item["template_id"] for item in service.list_templates()) == ["tpl_demo", "tpl_nmr"]
    assert [item["template_id"] for item in service.list_templates(keyword="NMR")] == ["tpl_nmr"]

    assert service.delete_template("tpl_demo", "1.0.0") is True
    assert service.get_template("tpl_demo", "1.0.0") is None


def test_list_templates_builds_catalog_once_per_device(fake_database) -> None:
    """同一台设备的多个模板，一次列表只构建一次目录。"""
    calls = {"count": 0}

    def counting_builder(device_key: str):
        """按设备取固定目录，并记下构建次数。"""
        calls["count"] += 1
        return copy.deepcopy(CATALOGS.get(device_key))

    service = WorkflowCanvasService(
        WorkflowTemplateRepository(fake_database),
        catalog_builder=counting_builder,
    )
    service.save(_payload(_legacy_graph()), author="zhangsan")
    service.save(_payload(_legacy_graph(), template_id="tpl_nmr", name="NMR 流程"), author="zhangsan")
    calls["count"] = 0

    listed = service.list_templates()

    assert sorted(item["template_id"] for item in listed) == ["tpl_demo", "tpl_nmr"]
    assert all(item["stale"] is False for item in listed)
    # 标准设备离线时每次构建都要等设备超时，列表里同一台设备的模板不能各等一次
    assert calls["count"] == 1


def test_reference_in_typed_task_param_is_accepted() -> None:
    """任务参数里的整串引用在运行时才解析，保存时不按字面字符串判类型。"""
    graph = _graph(
        "std-1",
        [
            _node("start", "start"),
            _node("step-1", "capability", deviceKey="std-1", actionKey="std.task_status", displayName="查询任务状态", params={"task_id": "T-1"}),
            _node(
                "step-2",
                "capability",
                deviceKey="std-1",
                actionKey="std.task_create",
                displayName="采集",
                params={
                    "task_type": "acquire",
                    "params": {"sample_name": "S-1", "scans": "${step-1.result.scans}"},
                },
            ),
            _node("end", "end"),
        ],
        [
            {"id": "e1", "source": "start", "target": "step-1"},
            {"id": "e2", "source": "step-1", "target": "step-2"},
            {"id": "e3", "source": "step-2", "target": "end"},
        ],
    )

    result = validate_graph(graph, STANDARD_CATALOG)

    assert result.ok is True, [issue.message for issue in result.issues]


def test_runtime_input_in_non_string_param_is_reported() -> None:
    """运行时输入只能填在字符串参数里，填在数字参数里给出中文提示。"""
    result = validate_graph(
        _task_graph(params={"sample_name": "S-1", "scans": "{input}"}),
        STANDARD_CATALOG,
    )

    assert result.ok is False
    assert result.issues[0].field == "params.params.scans"
    assert "只能填在字符串" in result.issues[0].message


def test_invalid_wait_settings_are_reported() -> None:
    """轮询间隔与最长等待不是数字或不是有限数时被拦下，而不是放行到运行期。"""
    for bad in ("abc", "inf", float("nan")):
        by_poll = validate_graph(_task_graph(poll_interval_seconds=bad), STANDARD_CATALOG)
        by_timeout = validate_graph(_task_graph(timeout_seconds=bad), STANDARD_CATALOG)

        assert by_poll.ok is False, bad
        assert "params.poll_interval_seconds" in [issue.field for issue in by_poll.issues]
        assert by_timeout.ok is False, bad
        assert "params.timeout_seconds" in [issue.field for issue in by_timeout.issues]

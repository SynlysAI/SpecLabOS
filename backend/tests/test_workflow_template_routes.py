"""工作流模板、画布与下发接口测试。"""

import copy
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.api.routes import workflow_canvas, workflow_templates, workflows
from app.repositories.workflow_repository import WorkflowRepository
from app.repositories.workflow_template_repository import WorkflowTemplateRepository
from app.services.workflow_canvas_service import WorkflowCanvasService
from main import app

CATALOG = {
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
    ],
    "task_types": [],
    "supported_actions": [],
    "info_available": True,
    "revision": "sha256:dev-1",
}


def _graph(**params) -> dict:
    """构造只有一个启动节点的画布。"""
    return {
        "format": "device-canvas/v1",
        "device_key": "dev-1",
        "nodes": [
            {"id": "start", "type": "start", "position": {"x": 0, "y": 0}},
            {
                "id": "step-1",
                "type": "capability",
                "position": {"x": 300, "y": 0},
                "data": {
                    "deviceKey": "dev-1",
                    "actionKey": "dev.start",
                    "displayName": "启动",
                    "params": params,
                },
            },
            {"id": "end", "type": "end", "position": {"x": 600, "y": 0}},
        ],
        "edges": [
            {"id": "e1", "source": "start", "target": "step-1"},
            {"id": "e2", "source": "step-1", "target": "end"},
        ],
    }


class EmptySmartAccessService:
    """没有任何模板的 SmartAccess 服务桩。"""

    def list_templates(self, **kwargs) -> list:
        """返回空模板列表。"""
        return []


def _install(fake_database, monkeypatch, catalogs=None) -> WorkflowCanvasService:
    """让画布、模板、下发三处路由都使用测试数据库与固定的能力目录。

    Args:
        fake_database: mongomock 测试数据库。
        monkeypatch: pytest monkeypatch 夹具。
        catalogs: 设备能力目录，键是设备标识。

    Returns:
        装配好的画布服务。
    """
    source = {"dev-1": CATALOG} if catalogs is None else catalogs
    service = WorkflowCanvasService(
        WorkflowTemplateRepository(fake_database),
        catalog_builder=lambda key: copy.deepcopy(source.get(key)),
    )
    for module in (workflow_canvas, workflow_templates, workflows):
        monkeypatch.setattr(module, "get_workflow_canvas_service", lambda: service)
    monkeypatch.setattr(
        workflows,
        "get_workflow_repository",
        lambda: WorkflowRepository(fake_database),
    )
    monkeypatch.setattr(
        workflow_templates,
        "get_smartaccess_service",
        lambda: EmptySmartAccessService(),
    )
    return service


def _save(
    client: TestClient,
    template_id: str = "tpl_demo",
    version: str = "1.0.0",
    params=None,
    **extra,
):
    """保存一个模板，extra 原样并入请求体（如 overwrite）。"""
    return client.post(
        "/api/workflow-canvas/save",
        json={
            "template_id": template_id,
            "template_version": version,
            "device_key": "dev-1",
            "name": "演示流程",
            "graph": _graph(**({"batch_id": 1} if params is None else params)),
            **extra,
        },
    )


def test_validate_endpoint_reports_issues(fake_database, monkeypatch) -> None:
    """校验接口返回校验结果，不落库。"""
    _install(fake_database, monkeypatch)
    client = TestClient(app)

    ok = client.post(
        "/api/workflow-canvas/validate",
        json={"device_key": "dev-1", "graph": _graph(batch_id=1)},
    )
    assert ok.status_code == 200
    assert ok.json()["ok"] is True

    bad = client.post(
        "/api/workflow-canvas/validate",
        json={"device_key": "dev-1", "graph": _graph()},
    )
    assert bad.json()["ok"] is False
    assert bad.json()["issues"][0]["field"] == "params.batch_id"

    missing = client.post(
        "/api/workflow-canvas/validate",
        json={"device_key": "no-such-device", "graph": _graph(batch_id=1)},
    )
    assert missing.json()["ok"] is False

    assert client.get("/api/workflow-templates").json()["items"] == []


def test_save_endpoint_creates_template_listed_as_api(fake_database, monkeypatch) -> None:
    """保存接口返回带布局的模板，统一列表里以 API 接入出现。"""
    _install(fake_database, monkeypatch)
    client = TestClient(app)

    saved = _save(client)

    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["layout"]["format"] == "device-canvas/v1"
    assert body["access_type"] == "api"
    assert body["runtime_input_keys"] == []

    listed = client.get("/api/workflow-templates").json()["items"]
    assert [(item["access_type"], item["template_id"]) for item in listed] == [
        ("api", "tpl_demo")
    ]


def test_unified_list_merges_smartaccess_templates(
    fake_database,
    monkeypatch,
    fake_smartaccess_service,
) -> None:
    """统一列表里 API 模板和 SmartAccess 模板并排，可按接入方式与来源筛选。"""
    _install(fake_database, monkeypatch)
    monkeypatch.setattr(
        workflow_templates,
        "get_smartaccess_service",
        lambda: fake_smartaccess_service,
    )
    client = TestClient(app)
    assert _save(client, template_id="tpl_api").status_code == 200
    published = client.post(
        "/api/smartaccess/templates/publish",
        json={
            "template_id": "tpl_sa",
            "template_version": "1.0.0",
            "source_device_id": "pc-1",
            "name": "站端流程",
            "workflow": {"metadata": {"workflow_id": "tpl_sa"}, "steps": []},
        },
    )
    assert published.status_code == 200, published.text

    everything = client.get("/api/workflow-templates").json()["items"]
    assert sorted(item["access_type"] for item in everything) == ["api", "smartaccess"]

    only_smartaccess = client.get(
        "/api/workflow-templates",
        params={"access_type": "smartaccess"},
    ).json()["items"]
    assert [item["template_id"] for item in only_smartaccess] == ["tpl_sa"]
    assert only_smartaccess[0]["source"] == "smartaccess"
    assert only_smartaccess[0]["source_device_id"] == "pc-1"

    keyword = client.get(
        "/api/workflow-templates",
        params={"keyword": "tpl_api"},
    ).json()["items"]
    assert [item["template_id"] for item in keyword] == ["tpl_api"]


def test_save_conflict_returns_next_version(fake_database, monkeypatch) -> None:
    """同版本重复保存返回 409 与建议版本。"""
    _install(fake_database, monkeypatch)
    client = TestClient(app)
    assert _save(client).status_code == 200

    conflict = _save(client)

    assert conflict.status_code == 409
    assert conflict.json()["detail"]["next_version"] == "1.0.1"


def test_save_overwrite_replaces_existing_version(fake_database, monkeypatch) -> None:
    """带 overwrite 重复保存返回 200，列表里仍只有一条且内容已更新、发布时间不变。"""
    _install(fake_database, monkeypatch)
    client = TestClient(app)
    first = _save(client)
    assert first.status_code == 200, first.text

    overwritten = _save(client, name="改名流程", overwrite=True)

    assert overwritten.status_code == 200, overwritten.text
    assert overwritten.json()["name"] == "改名流程"
    assert overwritten.json()["published_at"] == first.json()["published_at"]
    listed = client.get("/api/workflow-templates").json()["items"]
    assert [(item["template_id"], item["template_version"]) for item in listed] == [
        ("tpl_demo", "1.0.0")
    ]
    assert listed[0]["name"] == "改名流程"


def test_save_rejects_invalid_identity(fake_database, monkeypatch) -> None:
    """模板 ID 用了保留字时返回 400。"""
    _install(fake_database, monkeypatch)
    client = TestClient(app)

    response = _save(client, template_id="new")

    assert response.status_code == 400
    assert "保留字" in response.json()["detail"]


def test_detail_and_delete_api_template(fake_database, monkeypatch) -> None:
    """详情返回画布与工作流，删除后读不到。"""
    _install(fake_database, monkeypatch)
    client = TestClient(app)
    assert _save(client).status_code == 200

    detail = client.get("/api/workflow-templates/tpl_demo/versions/1.0.0")
    assert detail.status_code == 200
    body = detail.json()
    assert body["workflow"]["source"] == "template"
    assert body["layout"]["nodes"][1]["id"] == "step-1"

    assert (
        client.delete("/api/workflow-templates/tpl_demo/versions/1.0.0").status_code
        == 200
    )
    assert (
        client.get("/api/workflow-templates/tpl_demo/versions/1.0.0").status_code
        == 404
    )


def test_create_run_requires_runtime_inputs(fake_database, monkeypatch) -> None:
    """缺运行时输入时拒绝创建；填了以后创建排队中的运行并替换占位符。"""
    _install(fake_database, monkeypatch)
    client = TestClient(app)
    assert _save(client, params={"batch_id": 1, "sample": "样品 {input}"}).status_code == 200

    missing = client.post(
        "/api/workflow-runs",
        json={"template_id": "tpl_demo", "template_version": "1.0.0"},
    )
    assert missing.status_code == 400
    assert "step-1.params.sample" in missing.json()["detail"]

    created = client.post(
        "/api/workflow-runs",
        json={
            "template_id": "tpl_demo",
            "template_version": "1.0.0",
            "runtime_inputs": {"step-1.params.sample": "A-3"},
        },
    )
    assert created.status_code == 200, created.text
    run_id = created.json()["run_id"]

    stored = WorkflowRepository(fake_database).get_run(run_id)
    assert stored["status"] == "queued"
    assert stored["template_id"] == "tpl_demo"
    assert stored["trigger_source"] == "template"
    assert stored["step_runs"][0]["params"]["sample"] == "样品 A-3"


def test_create_run_lists_run_with_template_fields(
    fake_database,
    monkeypatch,
    fake_smartaccess_service,
) -> None:
    """任务列表里能看到运行所属的模板。"""
    _install(fake_database, monkeypatch)
    client = TestClient(app)
    assert _save(client).status_code == 200
    created = client.post(
        "/api/workflow-runs",
        json={"template_id": "tpl_demo", "template_version": "1.0.0"},
    )
    run_id = created.json()["run_id"]

    listed = client.get("/api/workflow-runs").json()["items"]

    item = next(item for item in listed if item["run_id"] == run_id)
    assert item["source"] == "speclabos"
    assert item["template_id"] == "tpl_demo"
    assert item["template_version"] == "1.0.0"
    assert item["device_key"] == "dev-1"


def test_run_list_interleaves_sources_by_start_time(
    fake_database,
    monkeypatch,
    fake_smartaccess_service,
) -> None:
    """统一任务列表按启动时间倒序，两种接入方式的任务穿插排列。"""
    _install(fake_database, monkeypatch)
    client = TestClient(app)
    assert _save(client).status_code == 200
    api_old = client.post(
        "/api/workflow-runs",
        json={"template_id": "tpl_demo", "template_version": "1.0.0"},
    ).json()["run_id"]
    api_new = client.post(
        "/api/workflow-runs",
        json={"template_id": "tpl_demo", "template_version": "1.0.0"},
    ).json()["run_id"]
    assert (
        client.post(
            "/api/smartaccess/templates/publish",
            json={
                "template_id": "tpl_sa",
                "template_version": "1.0.0",
                "source_device_id": "pc-1",
                "name": "站端流程",
                "workflow": {"metadata": {"workflow_id": "tpl_sa"}, "steps": []},
            },
        ).status_code
        == 200
    )
    smartaccess = client.post(
        "/api/smartaccess/runs",
        json={
            "template_id": "tpl_sa",
            "template_version": "1.0.0",
            "smartaccess_node_id": "pc-1",
            "target_device_id": "pc-1",
            "requested_by": "admin",
        },
    ).json()["run_id"]
    # 启动时间：较早的 API 任务、SmartAccess 任务、最新的 API 任务
    fake_database["workflow_runs"].update_one(
        {"run_id": api_old},
        {"$set": {"started_at": datetime(2026, 12, 11, 2, 0, tzinfo=timezone.utc)}},
    )
    fake_database["workflow_runs"].update_one(
        {"run_id": api_new},
        {"$set": {"started_at": datetime(2026, 12, 11, 4, 0, tzinfo=timezone.utc)}},
    )
    fake_database["smartaccess_runs"].update_one(
        {"run_id": smartaccess},
        {"$set": {"started_at": datetime(2026, 12, 11, 3, 0, tzinfo=timezone.utc)}},
    )

    listed = [item["run_id"] for item in client.get("/api/workflow-runs").json()["items"]]

    assert listed == [api_new, smartaccess, api_old]


def test_create_run_rejects_unknown_template(fake_database, monkeypatch) -> None:
    """模板不存在时返回 404。"""
    _install(fake_database, monkeypatch)
    client = TestClient(app)

    response = client.post(
        "/api/workflow-runs",
        json={"template_id": "tpl_none", "template_version": "1.0.0"},
    )

    assert response.status_code == 404


def test_create_run_blocks_template_whose_capabilities_changed(
    fake_database,
    monkeypatch,
) -> None:
    """保存后设备能力变了，下发被拦下而不是创建一个必然失败的任务。"""
    _install(fake_database, monkeypatch)
    client = TestClient(app)
    assert _save(client).status_code == 200

    shrunk = {**CATALOG, "actions": [], "revision": "sha256:dev-2"}
    _install(fake_database, monkeypatch, catalogs={"dev-1": shrunk})

    response = client.post(
        "/api/workflow-runs",
        json={"template_id": "tpl_demo", "template_version": "1.0.0"},
    )

    assert response.status_code == 409
    assert "设备能力已变化" in response.json()["detail"]["message"]

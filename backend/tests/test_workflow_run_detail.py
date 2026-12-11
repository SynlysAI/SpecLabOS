"""工作流运行详情的事件与数据结果测试。"""

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api.routes import workflows
from app.domain.models import (
    WorkflowDefinitionCreate,
    WorkflowStepDefinition,
)
from app.domain.run_event import RunEventType
from app.repositories.data_asset_repository import DataAssetRepository
from app.repositories.event_repository import EventRepository
from app.repositories.workflow_repository import WorkflowRepository
from app.services.event_bus import EventBus
from app.services.workflow_run_service import WorkflowRunService
from main import app


class FakeSmartAccessService:
    """只记录绑定调用的 SmartAccess 服务桩。"""

    def __init__(self) -> None:
        """初始化调用记录。"""
        self.bound: list[tuple[str, str]] = []

    def bind_data_file(self, run_id: str, file_id: str) -> dict:
        """记录绑定并返回文件投影。"""
        self.bound.append((run_id, file_id))
        return {"file_id": file_id, "from": "smartaccess", "bound": True}

    def unbind_data_file(self, run_id: str, file_id: str) -> dict:
        """记录解绑并返回文件投影。"""
        self.bound.append((run_id, file_id))
        return {"file_id": file_id, "from": "smartaccess", "bound": False}


def _create_run(repository: WorkflowRepository) -> str:
    """建一个已开始的运行并返回运行 ID。"""
    definition = repository.create_definition(
        WorkflowDefinitionCreate(
            name="两步流程",
            steps=[
                WorkflowStepDefinition(
                    step_id="step-1",
                    device_key="nmr_2278",
                    action_key="nmr.start_task",
                    display_name="开始任务",
                    params={"batch_id": 1},
                ),
                WorkflowStepDefinition(
                    step_id="step-2",
                    device_key="nmr_2278",
                    action_key="nmr.get_task_status",
                    display_name="查询任务状态",
                    params={"batch_id": 1},
                ),
            ],
        )
    )
    run = repository.create_run(definition, template_id="tpl_demo", template_version="1.0.0")
    repository.mark_run_started(run.run_id)
    return run.run_id


def _ingest(
    data_repository: DataAssetRepository,
    *,
    filename: str,
    device_run_id: str = "",
) -> dict:
    """直接通过仓储写入一条数据文件记录。"""
    return data_repository.create_file_asset(
        collector_id="nmr_collector",
        device_id="nmr_2278",
        data_type="result_data",
        asset_kind="file",
        asset_group_id=filename,
        root_name=filename,
        relative_path=filename,
        filename=filename,
        content_type="text/csv",
        file_size=16,
        file_hash=f"hash-{filename}",
        storage_bucket="speclabos-data",
        storage_key=f"nmr/{filename}",
        storage_uri=f"minio://speclabos-data/nmr/{filename}",
        metadata={"device_run_id": device_run_id} if device_run_id else {},
    )


def _build_service(fake_database) -> WorkflowRunService:
    """用测试数据库装配运行详情服务。"""
    return WorkflowRunService(
        WorkflowRepository(fake_database),
        FakeSmartAccessService(),
        data_repository=DataAssetRepository(fake_database),
        event_repository=EventRepository(fake_database),
    )


def test_attachments_include_events_and_suggestions(fake_database) -> None:
    """运行详情带上整理后的事件，以及时间窗内该设备的未绑定文件。"""
    repository = WorkflowRepository(fake_database)
    run_id = _create_run(repository)
    bus = EventBus(EventRepository(fake_database))
    bus.emit(
        run_id,
        RunEventType.STEP_STARTED,
        step_key="step-1",
        message="开始执行 nmr.start_task",
    )
    bus.emit(
        run_id,
        RunEventType.STEP_COMPLETED,
        step_key="step-1",
        payload={"task_id": "T-1"},
    )
    _ingest(DataAssetRepository(fake_database), filename="suggest.csv")

    attachments = _build_service(fake_database).attachments(repository.get_run(run_id))

    assert [event["event_type"] for event in attachments["events"]] == [
        "step_started",
        "step_completed",
    ]
    assert attachments["events"][1]["status"] == "success"
    assert attachments["events"][1]["step_index"] == 0
    assert attachments["events"][1]["payload"]["task_id"] == "T-1"
    assert attachments["events"][0]["payload"]["message"] == "开始执行 nmr.start_task"
    assert attachments["data_files"] == []
    assert [item["filename"] for item in attachments["data_suggestions"]] == [
        "suggest.csv"
    ]


def test_bind_and_unbind_file_for_api_run(fake_database) -> None:
    """绑定后文件进入已绑定列表，解绑后回到建议关联。"""
    repository = WorkflowRepository(fake_database)
    run_id = _create_run(repository)
    record = _ingest(DataAssetRepository(fake_database), filename="bound.csv")
    service = _build_service(fake_database)

    bound = service.bind_data_file(run_id, record["file_id"])

    assert bound["bound"] is True
    attachments = service.attachments(repository.get_run(run_id))
    assert [item["filename"] for item in attachments["data_files"]] == ["bound.csv"]
    assert attachments["data_suggestions"] == []

    unbound = service.unbind_data_file(run_id, record["file_id"])

    assert unbound["bound"] is False
    assert service.attachments(repository.get_run(run_id))["data_files"] == []


def test_bind_delegates_to_smartaccess_runs(fake_database) -> None:
    """SmartAccess 运行的绑定与解绑转给 SmartAccess 服务。"""
    service = _build_service(fake_database)

    bound = service.bind_data_file("sa_run_1", "F-1")
    unbound = service.unbind_data_file("sa_run_1", "F-1")

    assert bound == {"file_id": "F-1", "from": "smartaccess", "bound": True}
    assert unbound["bound"] is False


def test_bind_unknown_file_returns_404(fake_database) -> None:
    """文件不存在时返回 404。"""
    run_id = _create_run(WorkflowRepository(fake_database))

    with pytest.raises(HTTPException) as exc_info:
        _build_service(fake_database).bind_data_file(run_id, "no-such-file")

    assert exc_info.value.status_code == 404


def test_run_detail_route_returns_events_and_data(
    fake_database,
    monkeypatch,
) -> None:
    """运行详情接口对 API 运行也返回事件与数据结果。"""
    repository = WorkflowRepository(fake_database)
    run_id = _create_run(repository)
    EventBus(EventRepository(fake_database)).emit(
        run_id,
        RunEventType.STEP_STARTED,
        step_key="step-1",
    )
    _ingest(DataAssetRepository(fake_database), filename="suggest.csv")
    monkeypatch.setattr(workflows, "get_workflow_run_service", lambda: _build_service(fake_database))
    monkeypatch.setattr(workflows, "get_workflow_repository", lambda: repository)
    client = TestClient(app)

    body = client.get(f"/api/workflow-runs/{run_id}").json()

    assert body["source"] == "speclabos"
    assert body["template_id"] == "tpl_demo"
    assert body["device_key"] == "nmr_2278"
    assert body["error"] == ""
    assert [event["event_type"] for event in body["events"]] == ["step_started"]
    assert [item["filename"] for item in body["data_suggestions"]] == ["suggest.csv"]
    assert body["data_files"] == []


def test_run_detail_route_exposes_interrupted_reason(fake_database, monkeypatch) -> None:
    """被服务重启中断的运行，详情里写明失败原因，步骤上也带原因。"""
    repository = WorkflowRepository(fake_database)
    run_id = _create_run(repository)
    repository.mark_step_running(run_id=run_id, step_index=0, current_step_index=1)
    repository.mark_interrupted_runs_failed()
    monkeypatch.setattr(workflows, "get_workflow_run_service", lambda: _build_service(fake_database))
    monkeypatch.setattr(workflows, "get_workflow_repository", lambda: repository)
    client = TestClient(app)

    body = client.get(f"/api/workflow-runs/{run_id}").json()

    assert body["status"] == "failed"
    assert body["error"] == "服务重启，运行被中断"
    assert body["steps"][0]["status"] == "failed"
    assert body["steps"][0]["result"] == {"error": "服务重启，运行被中断"}


def test_data_binding_routes_work_for_api_runs(fake_database, monkeypatch) -> None:
    """通用绑定接口能绑定与解绑 API 运行的数据文件。"""
    repository = WorkflowRepository(fake_database)
    run_id = _create_run(repository)
    record = _ingest(DataAssetRepository(fake_database), filename="bound.csv")
    monkeypatch.setattr(workflows, "get_workflow_run_service", lambda: _build_service(fake_database))
    monkeypatch.setattr(workflows, "get_workflow_repository", lambda: repository)
    client = TestClient(app)

    bound = client.post(
        f"/api/workflow-runs/{run_id}/data-bindings",
        json={"file_id": record["file_id"]},
    )
    assert bound.status_code == 200
    assert bound.json()["bound"] is True

    assert (
        client.post(f"/api/workflow-runs/{run_id}/data-bindings", json={}).status_code
        == 400
    )

    unbound = client.delete(
        f"/api/workflow-runs/{run_id}/data-bindings/{record['file_id']}"
    )
    assert unbound.status_code == 200
    assert unbound.json()["bound"] is False

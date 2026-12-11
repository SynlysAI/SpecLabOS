"""工作流调度器与启动清理测试。"""

from app.domain.models import WorkflowDefinitionCreate, WorkflowStepDefinition
from app.repositories.workflow_repository import WorkflowRepository
from app.runners.device_lock_manager import DeviceLockManager
from app.runners.workflow_dispatcher import WorkflowDispatcher
from app.domain.enums import StepRunStatus


class RecordingRunner:
    """记录每次执行时拿到的前序结果的运行器桩。"""

    def __init__(self) -> None:
        """初始化调用记录。"""
        self.calls: list[tuple[str, dict]] = []

    def run_step(
        self,
        run_id: str,
        step: dict,
        previous_results: dict | None = None,
    ) -> tuple[StepRunStatus, dict]:
        """记下步骤与前序结果，返回成功。

        Args:
            run_id: 运行标识。
            step: 步骤。
            previous_results: 前面已完成步骤的结果。

        Returns:
            成功状态与一个带任务 ID 的结果。
        """
        self.calls.append((step["step_id"], dict(previous_results or {})))
        return StepRunStatus.SUCCESS, {"task_id": f"T-{step['step_id']}"}


def _steps() -> list[WorkflowStepDefinition]:
    """构造两步流程。"""
    return [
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
    ]


def _create_queued_run(repository: WorkflowRepository) -> str:
    """建一个排队中的运行并返回运行 ID。"""
    definition = repository.create_definition(
        WorkflowDefinitionCreate(name="两步流程", steps=_steps())
    )
    run = repository.create_run(definition)
    repository.mark_run_queued(run.run_id)
    return run.run_id


def test_dispatcher_passes_previous_results_to_later_steps(fake_database) -> None:
    """后一步拿得到前一步的结果。"""
    repository = WorkflowRepository(fake_database)
    run_id = _create_queued_run(repository)
    runner = RecordingRunner()

    WorkflowDispatcher(repository, runner, DeviceLockManager())._execute_run(run_id)

    assert runner.calls[0] == ("step-1", {})
    assert runner.calls[1][0] == "step-2"
    assert runner.calls[1][1] == {"step-1": {"task_id": "T-step-1"}}
    assert repository.get_run(run_id)["status"] == "success"


def test_create_run_carries_template_fields(fake_database) -> None:
    """运行记录带上所属模板。"""
    repository = WorkflowRepository(fake_database)
    definition = repository.create_definition(
        WorkflowDefinitionCreate(name="带模板的流程", steps=_steps())
    )

    run = repository.create_run(definition, template_id="tpl_demo", template_version="1.0.0")

    assert run.template_id == "tpl_demo"
    stored = repository.get_run(run.run_id)
    assert stored["template_id"] == "tpl_demo"
    assert stored["template_version"] == "1.0.0"


def test_mark_interrupted_runs_failed_only_touches_running_runs(fake_database) -> None:
    """启动清理只处理运行中的任务，排队中的原样保留。"""
    repository = WorkflowRepository(fake_database)
    running_id = _create_queued_run(repository)
    repository.mark_run_started(running_id)
    repository.mark_step_running(
        run_id=running_id,
        step_index=0,
        current_step_index=1,
    )
    queued_id = _create_queued_run(repository)

    count = repository.mark_interrupted_runs_failed()

    assert count == 1
    failed = repository.get_run(running_id)
    assert failed["status"] == "failed"
    assert failed["summary"]["error"] == "服务重启，运行被中断"
    assert failed["summary"]["reason"] == "interrupted_by_restart"
    assert failed["step_runs"][0]["status"] == "failed"
    # 被中断的步骤要带上原因，运行详情里才看得出这次失败是服务重启造成的
    assert failed["step_runs"][0]["result"] == {"error": "服务重启，运行被中断"}
    assert repository.get_run(queued_id)["status"] == "queued"
    assert repository.mark_interrupted_runs_failed() == 0

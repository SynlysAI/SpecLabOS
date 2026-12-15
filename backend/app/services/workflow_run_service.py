"""工作流运行详情的附加信息：事件与数据结果。"""

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from app.domain.run_event import RunEvent
from app.repositories.data_asset_repository import DataAssetRepository
from app.repositories.workflow_repository import WorkflowRepository
from app.services.smartaccess_service import SmartAccessService
from app.services.smartaccess_service import _project_data_file as project_data_file

DATA_RESULT_LIMIT = 50
DATA_BINDING_GRACE_SECONDS = 600

RUN_EVENT_STATUS: dict[str, str] = {
    "queued": "queued",
    "accepted": "accepted",
    "running": "running",
    "step_started": "running",
    "step_completed": "success",
    "step_failed": "failed",
    "finished": "success",
    "failed": "failed",
    "cancelled": "cancelled",
}


def serialize_run_event(event: RunEvent, step_runs: list[dict]) -> dict:
    """把平台的运行事件整理成与 SmartAccess 事件相同的字段。

    Args:
        event: 运行事件。
        step_runs: 运行记录里的步骤列表，用来定位步骤序号。

    Returns:
        含 event_id、event_type、status、step_id、step_index、payload、created_at 的事件字典。
    """
    step_id = str(event.step_key or "")
    step_index = next(
        (
            index
            for index, step in enumerate(step_runs)
            if str(step.get("step_id") or "") == step_id
        ),
        None,
    )
    payload = dict(event.payload or {})
    if event.message:
        payload = {**payload, "message": event.message}
    return {
        "event_id": event.event_id,
        "run_id": event.run_id,
        "event_type": event.event_type.value,
        "status": RUN_EVENT_STATUS.get(event.event_type.value, ""),
        "step_id": step_id,
        "step_index": step_index,
        "payload": payload,
        "created_at": event.timestamp.isoformat(),
    }


class WorkflowRunService:
    """工作流运行详情的事件与数据结果。"""

    def __init__(
        self,
        workflow_repository: WorkflowRepository,
        smartaccess_service: SmartAccessService,
        data_repository: DataAssetRepository | None = None,
        event_repository=None,
    ) -> None:
        """初始化运行详情服务。

        Args:
            workflow_repository: 工作流仓储，用来区分 API 运行与 SmartAccess 运行。
            smartaccess_service: SmartAccess 服务，SmartAccess 运行的绑定转给它。
            data_repository: 数据资产仓储，为空时不返回数据结果。
            event_repository: 运行事件仓储，为空时不返回事件。
        """
        self._workflow_repository = workflow_repository
        self._smartaccess_service = smartaccess_service
        self._data_repository = data_repository
        self._event_repository = event_repository

    def attachments(self, run_record: dict) -> dict:
        """返回运行详情要附带的事件与数据结果。

        Args:
            run_record: workflow_runs 里的运行记录。

        Returns:
            含 events、data_files、data_suggestions 的字典。
        """
        step_runs = list(run_record.get("step_runs") or [])
        events: list[dict] = []
        if self._event_repository is not None:
            events = [
                serialize_run_event(event, step_runs)
                for event in self._event_repository.get_events(str(run_record.get("run_id") or ""))
            ]
        data_files, data_suggestions = self.data_results(run_record)
        return {
            "events": events,
            "data_files": data_files,
            "data_suggestions": data_suggestions,
        }

    def data_results(
        self,
        run_record: dict,
    ) -> tuple[list[dict], list[dict]]:
        """计算运行已绑定的文件与时间窗内建议关联的文件。

        建议关联按"设备加任务时间窗"计算，规则与 SmartAccess 运行一致。

        Args:
            run_record: 运行记录。

        Returns:
            （已绑定文件列表，建议关联文件列表）。
        """
        if self._data_repository is None:
            return [], []
        run_id = str(run_record.get("run_id") or "")
        device_ids = list(
            dict.fromkeys(
                str(step.get("device_key") or "")
                for step in run_record.get("step_runs") or []
                if step.get("device_key")
            )
        )
        start_iso, end_iso = _binding_window(run_record)
        bound = [
            project_data_file(item)
            for item in self._data_repository.find_files_by_run(
                run_id,
                limit=DATA_RESULT_LIMIT,
            )
        ]
        suggestions: list[dict] = []
        if start_iso and end_iso:
            suggestions = [
                project_data_file(item)
                for item in self._data_repository.find_unbound_files_in_window(
                    device_ids,
                    start_iso,
                    end_iso,
                    limit=DATA_RESULT_LIMIT,
                )
            ]
        return bound, suggestions

    def bind_data_file(self, run_id: str, file_id: str) -> dict:
        """把数据文件绑定到运行，API 运行与 SmartAccess 运行通用。

        Args:
            run_id: 运行标识。
            file_id: 数据文件 ID。

        Returns:
            绑定后的文件投影。

        Raises:
            HTTPException: 运行或文件不存在、数据资产服务不可用。
        """
        if self._workflow_repository.get_run(run_id) is None:
            return self._smartaccess_service.bind_data_file(run_id, file_id)
        if self._data_repository is None:
            raise HTTPException(status_code=503, detail="数据资产服务不可用")
        record = self._data_repository.bind_file_to_run(file_id, run_id)
        if record is None:
            raise HTTPException(status_code=404, detail="数据文件不存在")
        return project_data_file(record)

    def unbind_data_file(self, run_id: str, file_id: str) -> dict:
        """解除数据文件与运行的绑定。

        Args:
            run_id: 运行标识。
            file_id: 数据文件 ID。

        Returns:
            解绑后的文件投影。

        Raises:
            HTTPException: 运行或文件不存在、数据资产服务不可用。
        """
        if self._workflow_repository.get_run(run_id) is None:
            return self._smartaccess_service.unbind_data_file(run_id, file_id)
        if self._data_repository is None:
            raise HTTPException(status_code=503, detail="数据资产服务不可用")
        record = self._data_repository.unbind_file_from_run(file_id, run_id)
        if record is None:
            raise HTTPException(
                status_code=404,
                detail="数据文件不存在或未绑定到该运行",
            )
        return project_data_file(record)


def _binding_window(run_record: dict) -> tuple[str, str]:
    """计算运行的数据关联时间窗。

    窗口从任务开始时间起，到任务结束时间加宽限期止；未结束的任务以当前时间为界。

    Args:
        run_record: 运行记录。

    Returns:
        （开始 ISO 文本, 结束 ISO 文本）；开始时间不可识别时两个都是空串。
    """
    start = run_record.get("started_at") or run_record.get("created_at")
    if not isinstance(start, datetime):
        return "", ""
    end = run_record.get("finished_at")
    end = end if isinstance(end, datetime) else datetime.now(timezone.utc)
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    if end.tzinfo is None:
        end = end.replace(tzinfo=timezone.utc)
    window_end = end + timedelta(seconds=DATA_BINDING_GRACE_SECONDS)
    return (
        start.astimezone(timezone.utc).isoformat(),
        window_end.astimezone(timezone.utc).isoformat(),
    )

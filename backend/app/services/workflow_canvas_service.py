"""API 设备画布编排：校验、转换与保存。"""

import copy
from datetime import datetime, timezone
from typing import Any, Callable

from fastapi import HTTPException
from jsonschema import Draft202012Validator

from app.adapters.standard_api_config import action_suffix
from app.domain.step_params import (
    BUILTIN_WAIT_ACTION,
    collect_malformed_references,
    collect_reference_step_ids,
    extract_runtime_input_keys,
)
from app.repositories.workflow_template_repository import (
    WorkflowTemplateRepository,
    WorkflowTemplateVersionExists,
)
from app.schemas.workflow_canvas import (
    DeviceCanvasGraph,
    DeviceCanvasIssue,
    DeviceCanvasNode,
    DeviceCanvasSaveRequest,
    DeviceCanvasValidationResponse,
)
from app.services.canvas_graph import CanvasChainError, chain_order
from app.services.device_catalog_service import build_device_catalog, is_stale_template
from app.services.template_identity import next_version, validate_template_identity

MAX_WAIT_SECONDS = 86400
MIN_POLL_INTERVAL_SECONDS = 1
MAX_TASK_TIMEOUT_SECONDS = 604800
DEFAULT_POLL_INTERVAL_SECONDS = 5
DEFAULT_TASK_TIMEOUT_SECONDS = 3600


def graph_to_workflow(graph: DeviceCanvasGraph, *, template_id: str, author: str) -> dict:
    """把画布转换成工作流，形状同 SLS-TL-01 第 2 章。

    Args:
        graph: 画布。
        template_id: 模板 ID，同时作为初始名称。
        author: 创建人。

    Returns:
        含 name、device_key、description、created_by、source、steps 的字典。

    Raises:
        CanvasChainError: 画布不是单链。
    """
    return {
        "name": template_id,
        "device_key": graph.device_key,
        "description": "",
        "created_by": author,
        "source": "template",
        "steps": [_step_from_node(node, graph.device_key) for node in chain_order(graph)],
    }


def validate_graph(graph: DeviceCanvasGraph, catalog: dict) -> DeviceCanvasValidationResponse:
    """校验画布能否转换成该设备可执行的工作流。

    Args:
        graph: 画布。
        catalog: 设备能力目录。

    Returns:
        校验结果；结构不满足单链时只返回结构问题。
    """
    try:
        order = chain_order(graph)
    except CanvasChainError as exc:
        return DeviceCanvasValidationResponse(
            ok=False,
            issues=[DeviceCanvasIssue(node_id=exc.node_id, message=exc.message)],
        )
    if not order:
        return DeviceCanvasValidationResponse(
            ok=False,
            issues=[DeviceCanvasIssue(message="画布上还没有动作节点，请至少添加一个动作")],
        )
    issues: list[DeviceCanvasIssue] = []
    previous_ids: set[str] = set()
    for node in order:
        issues.extend(_validate_node(node, graph.device_key, catalog, previous_ids))
        previous_ids.add(node.id)
    return DeviceCanvasValidationResponse(ok=not issues, issues=issues)


class WorkflowCanvasService:
    """API 设备画布的校验、保存与模板查询。"""

    def __init__(
        self,
        template_repository: WorkflowTemplateRepository,
        catalog_builder: Callable[[str], dict | None] = build_device_catalog,
    ) -> None:
        """初始化画布服务。

        Args:
            template_repository: 工作流模板仓储。
            catalog_builder: 按设备标识构造能力目录的函数，测试时可替换。
        """
        self._templates = template_repository
        self._catalog_builder = catalog_builder

    def validate(
        self,
        device_key: str,
        graph: DeviceCanvasGraph,
    ) -> DeviceCanvasValidationResponse:
        """按设备当前的能力目录校验画布。

        Args:
            device_key: 设备标识。
            graph: 画布。

        Returns:
            校验结果；设备不存在时视为一条问题。
        """
        catalog = self._catalog_builder(device_key)
        if catalog is None:
            return DeviceCanvasValidationResponse(
                ok=False,
                issues=[DeviceCanvasIssue(message="设备不存在或未接入平台")],
            )
        return validate_graph(graph, catalog)

    def save(self, payload: DeviceCanvasSaveRequest, author: str) -> dict:
        """校验画布、转换成工作流并保存为新的模板版本。

        Args:
            payload: 保存请求。
            author: 创建人。

        Returns:
            入库后的模板记录。

        Raises:
            HTTPException: 标识不合法（400）、设备不存在（404）、校验不通过（422）
                或版本已存在（409）。
        """
        identity_error = validate_template_identity(
            payload.template_id,
            payload.template_version,
        )
        if identity_error:
            raise HTTPException(status_code=400, detail=identity_error)
        if (payload.graph.device_key or "") != payload.device_key:
            raise HTTPException(
                status_code=400,
                detail="画布 JSON 的 device_key 与请求的 device_key 不一致",
            )
        catalog = self._catalog_builder(payload.device_key)
        if catalog is None:
            raise HTTPException(status_code=404, detail="设备不存在或未接入平台")
        result = validate_graph(payload.graph, catalog)
        if not result.ok:
            raise HTTPException(
                status_code=422,
                detail=[issue.model_dump() for issue in result.issues],
            )
        workflow = graph_to_workflow(
            payload.graph,
            template_id=payload.template_id,
            author=author,
        )
        workflow["name"] = payload.name.strip() or payload.template_id
        now = _now_text()
        record = {
            "template_id": payload.template_id,
            "template_version": payload.template_version,
            "name": workflow["name"],
            "description": "",
            "remark": payload.remark.strip(),
            "device_key": payload.device_key,
            "access_type": "api",
            "source": "web",
            "status": "published",
            "workflow": workflow,
            "layout": payload.graph.model_dump(mode="json"),
            "step_count": len(workflow["steps"]),
            "catalog_revision": str(catalog.get("revision") or ""),
            "published_by": author,
            "published_at": now,
            "updated_at": now,
        }
        try:
            return self._decorate(self._templates.insert(record))
        except WorkflowTemplateVersionExists as exc:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "该模板版本已存在，工作流模板的版本不可覆盖",
                    "next_version": next_version(payload.template_version),
                },
            ) from exc

    def get_template(self, template_id: str, template_version: str) -> dict | None:
        """读取模板详情，附上运行时输入的键与待复核标记。

        Args:
            template_id: 模板 ID。
            template_version: 模板版本。

        Returns:
            模板记录；不存在时为 None。
        """
        record = self._templates.get(template_id, template_version)
        if record is None:
            return None
        return self._decorate(record)

    def list_templates(
        self,
        keyword: str | None = None,
        device_key: str | None = None,
    ) -> list[dict]:
        """查询 API 设备画布保存的模板。

        Args:
            keyword: 模糊匹配模板 ID、版本与名称。
            device_key: 按目标设备过滤。

        Returns:
            带待复核标记的模板记录列表。
        """
        return [
            self._decorate(record)
            for record in self._templates.list(keyword=keyword, device_key=device_key)
        ]

    def delete_template(self, template_id: str, template_version: str) -> bool:
        """删除模板版本。

        Args:
            template_id: 模板 ID。
            template_version: 模板版本。

        Returns:
            是否删除了记录。
        """
        return self._templates.delete(template_id, template_version)

    def assert_dispatchable(self, template: dict) -> None:
        """下发前按设备当前的能力目录复核模板。

        Args:
            template: 模板记录，需带 layout 与 device_key。

        Raises:
            HTTPException: 设备已不存在（404），或模板引用的能力已变化（409）。
        """
        catalog = self._catalog_builder(str(template.get("device_key") or ""))
        if catalog is None:
            raise HTTPException(
                status_code=404,
                detail="模板所属的设备已不存在或未接入平台",
            )
        layout = template.get("layout") or {}
        if not layout.get("nodes"):
            return
        result = validate_graph(DeviceCanvasGraph.model_validate(layout), catalog)
        if not result.ok:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "模板引用的设备能力已变化，请复核并重新保存后再下发",
                    "issues": [issue.model_dump() for issue in result.issues],
                },
            )

    def _decorate(self, record: dict) -> dict:
        """给模板记录补上运行时输入的键与待复核标记。

        Args:
            record: 模板记录。

        Returns:
            补充后的模板记录。
        """
        item = dict(record)
        steps = (item.get("workflow") or {}).get("steps") or []
        item["runtime_input_keys"] = extract_runtime_input_keys(steps)
        catalog = self._catalog_builder(str(item.get("device_key") or ""))
        item["stale"] = is_stale_template(item, catalog)
        return item


def _step_from_node(node: DeviceCanvasNode, device_key: str) -> dict:
    """把一个画布节点转换成工作流步骤。

    Args:
        node: 画布节点。
        device_key: 画布设备，等待节点与没写设备的节点用它。

    Returns:
        工作流步骤字典。
    """
    data = node.data or {}
    if node.type == "wait":
        return {
            "step_id": node.id,
            "device_key": device_key,
            "action_key": BUILTIN_WAIT_ACTION,
            "display_name": "等待",
            "params": {"wait_seconds": _to_number(data.get("waitSeconds"), 1.0)},
            "confirm_params": {},
        }
    params = copy.deepcopy(data.get("params") or {})
    if not isinstance(params, dict):
        params = {}
    if data.get("description"):
        params["description"] = str(data["description"])
    return {
        "step_id": node.id,
        "device_key": str(data.get("deviceKey") or device_key),
        "action_key": str(data.get("actionKey") or ""),
        "display_name": str(data.get("displayName") or data.get("actionKey") or node.id),
        "params": params,
        "confirm_params": {},
    }


def _validate_node(
    node: DeviceCanvasNode,
    device_key: str,
    catalog: dict,
    previous_ids: set[str],
) -> list[DeviceCanvasIssue]:
    """校验一个动作节点。

    Args:
        node: 画布节点。
        device_key: 画布设备。
        catalog: 设备能力目录。
        previous_ids: 链上靠前的步骤 ID。

    Returns:
        问题列表；没有问题时为空列表。
    """
    data = node.data or {}
    if node.type == "wait":
        wait_seconds = _to_number(data.get("waitSeconds"), 0)
        if wait_seconds <= 0 or wait_seconds > MAX_WAIT_SECONDS:
            return [
                DeviceCanvasIssue(
                    node_id=node.id,
                    field="waitSeconds",
                    message=f"等待时长需大于 0 且不超过 {MAX_WAIT_SECONDS} 秒",
                )
            ]
        return []
    params = data.get("params")
    if params is not None and not isinstance(params, dict):
        return [
            DeviceCanvasIssue(node_id=node.id, field="params", message="参数必须是对象")
        ]
    params = params or {}
    issues: list[DeviceCanvasIssue] = []
    for source in collect_malformed_references(params):
        issues.append(
            DeviceCanvasIssue(
                node_id=node.id,
                message=(
                    f"参数引用 {source} 的写法不正确，"
                    "应写成 ${步骤ID.字段路径}，如 ${step-1.task_id}"
                ),
            )
        )
    for step_id, source in collect_reference_step_ids(params):
        if step_id not in previous_ids:
            issues.append(
                DeviceCanvasIssue(
                    node_id=node.id,
                    message=f"参数引用 {source} 只能引用链上靠前的步骤",
                )
            )
    if str(data.get("deviceKey") or device_key) != device_key:
        issues.append(
            DeviceCanvasIssue(
                node_id=node.id,
                field="deviceKey",
                message="节点所属设备与画布设备不一致",
            )
        )
        return issues
    action_key = str(data.get("actionKey") or "")
    action = next(
        (
            item
            for item in catalog.get("actions") or []
            if item.get("action_key") == action_key
        ),
        None,
    )
    if action is None:
        issues.append(
            DeviceCanvasIssue(
                node_id=node.id,
                field="actionKey",
                message=(
                    f"动作「{action_key or '未选择'}」不在该设备的能力目录里，"
                    "设备能力可能已更新"
                ),
            )
        )
        return issues
    if catalog.get("standard") and action_suffix(action_key) == "task_create":
        issues.extend(_validate_task_node(node, params, catalog))
    else:
        issues.extend(
            _validate_required_params(node, params, action.get("parameter_schema") or {})
        )
    return issues


def _validate_required_params(
    node: DeviceCanvasNode,
    params: dict,
    schema: dict,
) -> list[DeviceCanvasIssue]:
    """校验必填参数，只查有没有填，不按类型严查。

    历史接口设备的参数一直是这么用的，严查会把现有流程拦下来。

    Args:
        node: 画布节点。
        params: 节点参数。
        schema: 能力的参数定义。

    Returns:
        问题列表。
    """
    issues: list[DeviceCanvasIssue] = []
    for name in schema.get("required") or []:
        if _is_empty(params.get(name)):
            issues.append(
                DeviceCanvasIssue(
                    node_id=node.id,
                    field=f"params.{name}",
                    message=f"请填写参数 {name}",
                )
            )
    return issues


def _validate_task_node(
    node: DeviceCanvasNode,
    params: dict,
    catalog: dict,
) -> list[DeviceCanvasIssue]:
    """校验标准设备的任务节点：任务类型、任务参数与等待设置。

    Args:
        node: 画布节点。
        params: 节点参数。
        catalog: 设备能力目录。

    Returns:
        问题列表。
    """
    issues: list[DeviceCanvasIssue] = []
    task_type = str(params.get("task_type") or "").strip()
    if not task_type:
        return [
            DeviceCanvasIssue(
                node_id=node.id,
                field="params.task_type",
                message="请选择任务类型",
            )
        ]
    definition = next(
        (
            item
            for item in catalog.get("task_types") or []
            if item.get("task_type") == task_type
        ),
        None,
    )
    if catalog.get("info_available", True) and definition is None:
        return [
            DeviceCanvasIssue(
                node_id=node.id,
                field="params.task_type",
                message=f"任务类型「{task_type}」不在设备的任务类型清单里",
            )
        ]
    if definition is not None:
        issues.extend(
            _validate_task_params(
                node,
                params.get("params"),
                definition.get("params_schema") or {"type": "object"},
            )
        )
    poll_interval = _to_number(
        params.get("poll_interval_seconds"),
        DEFAULT_POLL_INTERVAL_SECONDS,
    )
    if poll_interval < MIN_POLL_INTERVAL_SECONDS:
        issues.append(
            DeviceCanvasIssue(
                node_id=node.id,
                field="params.poll_interval_seconds",
                message="轮询间隔不能小于 1 秒",
            )
        )
    timeout = _to_number(params.get("timeout_seconds"), DEFAULT_TASK_TIMEOUT_SECONDS)
    if timeout < 1 or timeout > MAX_TASK_TIMEOUT_SECONDS:
        issues.append(
            DeviceCanvasIssue(
                node_id=node.id,
                field="params.timeout_seconds",
                message=f"最长等待需在 1 到 {MAX_TASK_TIMEOUT_SECONDS} 秒之间",
            )
        )
    return issues


def _validate_task_params(
    node: DeviceCanvasNode,
    task_params: Any,
    schema: dict,
) -> list[DeviceCanvasIssue]:
    """按任务类型的参数定义完整校验任务参数。

    Args:
        node: 画布节点。
        task_params: 任务参数，即节点参数里的 params。
        schema: 该任务类型的参数定义。

    Returns:
        问题列表。
    """
    if task_params is None:
        task_params = {}
    if not isinstance(task_params, dict):
        return [
            DeviceCanvasIssue(
                node_id=node.id,
                field="params.params",
                message="任务参数必须是对象",
            )
        ]
    issues: list[DeviceCanvasIssue] = []
    validator = Draft202012Validator(schema)
    errors = sorted(
        validator.iter_errors(task_params),
        key=lambda error: str(list(error.absolute_path)),
    )
    for error in errors:
        path = ".".join(str(part) for part in error.absolute_path)
        field = f"params.params.{path}" if path else "params.params"
        issues.append(
            DeviceCanvasIssue(
                node_id=node.id,
                field=field,
                message=f"任务参数不合法：{error.message}",
            )
        )
    return issues


def _is_empty(value: Any) -> bool:
    """判断参数值算不算没填。"""
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, dict)):
        return len(value) == 0
    return False


def _to_number(value: Any, default: float) -> float:
    """把画布里的数值转成 float，无法转换时取默认值。"""
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _now_text() -> str:
    """返回当前 UTC ISO 时间文本。"""
    return datetime.now(timezone.utc).isoformat()

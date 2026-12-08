# SmartAccess 画布编排与模板统一（SpecLabOS 侧）实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在 SpecLabOS 上接收站端发布的锚点配置，并提供画布编排：把动作节点连成一条线、配好参数、保存为云端模板（`source = web`），下发沿用现有 `create_run`。

**Architecture:** 后端新增画布 Schema 与一个纯函数服务（单链判定、校验、转换成与站端模板同形的工作流字典），保存时只插入不覆盖；设备同步多存一份锚点配置；运行消息多带 `expires_at`，运行记录多带 `template_source`。前端在现有模板页加来源与「新建」，新增一个全屏画板页（React Flow），节点内直接配置全部参数。

**Tech Stack:** FastAPI + pydantic v2 + MongoDB（测试用 mongomock）；React 18 + antd 5 + `@xyflow/react` + Vite；pytest。

**Spec:** `docs/superpowers/specs/2026-12-07-smartaccess-canvas-workflow-design.md`（跨仓库契约以它的 §5 为准）

## Global Constraints

- 分支：在仓库根目录执行 `git checkout develop` 后新建 `feature/workflow-orchestration`，所有提交都落在这个分支上。
- 工作目录：后端命令在 `backend/` 下执行，Python 环境用 `conda run -n SpecLabOS python ...`；前端命令在 `frontend/` 下执行。
- Python 代码遵循 PEP8：函数写中文 docstring，带 `Args:` / `Returns:`，模块内函数顺序为类方法按 `__init__`、`@staticmethod`、public、`_private` 排列。
- 前端是 JSX（不是 TS），函数写中文 JSDoc，带 `Args:` / `Returns:`。
- 提交消息用中文「标题 + 要点列表」，不加任何共同编辑署名。
- 画布 JSON 的 `format` 固定为 `sa-canvas/v1`；模板 `source` 只取 `smartaccess`（站端发布）和 `web`（云端创建）。
- 不改 `create_run` 的取模板与运行时输入解析逻辑，只在发出的消息里加 `expires_at`、在运行记录里加 `template_source`。
- 功能分支上不改版本号。
- 只给核心链路写自动化测试；前端没有测试框架，靠手工走查。

## Review Focus

1. 旧版站端再次同步设备（请求不带锚点字段）时，不能把平台上已有的锚点清空。测试在任务 1。
2. 设备锚点配置里 `views` 为空、锚点全在顶层 `anchors` 时，这些锚点应视为属于 `main` 视图，画布可以选用。测试在任务 2。
3. 直接调保存接口时模板 ID 含路径分隔符或 `..`，必须返回 400 且不落库（站端会拿它当目录名）。测试在任务 3。
4. 设备 ID 是中文加连字符，经 URL 编码后读取设备详情必须能读到。测试在任务 1。
5. 站端模板的工作流里含画布表达不了的字段（例如 `min_confidence`）时，只读视图要照常展示，并禁用「另存为云端副本」。测试在任务 5。

---

### Task 1: 设备锚点的存储与读接口

**Files:**
- Create: 无
- Modify: `backend/app/schemas/smartaccess.py`（`SmartAccessDeviceSyncRequest` 及其后的设备图片模型之间）
- Modify: `backend/app/repositories/smartaccess_device_repository.py`（`upsert_device`，并新增 `get_device`）
- Modify: `backend/app/api/routes/smartaccess.py`（`sync_device`，新增两个 GET 路由）
- Test: `backend/tests/test_smartaccess_routes.py`
- 提交：`docs/superpowers/specs/2026-12-07-smartaccess-canvas-workflow-design.md` 与本计划文件

**Interfaces:**
- Consumes: 无（首个任务）
- Produces:
  - `POST /api/smartaccess/devices/sync` 接受可选的 `anchors_revision: str`、`anchors: dict | None`
  - `GET /api/smartaccess/devices` 返回 `{items: [{device_id, node_id, name, window_title, anchors_revision, anchors_updated_at, updated_at, published_by}]}`
  - `GET /api/smartaccess/devices/{device_id}` 返回上述字段加 `anchors`，不存在时 404
  - `SmartAccessDeviceRepository.get_device(device_id) -> dict | None`（任务 3 使用）

- [x] **Step 1: 建分支并提交设计与计划文档**

在仓库根目录执行：

```bash
git checkout develop
git checkout -b feature/workflow-orchestration
git add docs/superpowers/specs/2026-12-07-smartaccess-canvas-workflow-design.md docs/superpowers/plans/2026-12-07-smartaccess-canvas-workflow.md
git commit -m "文档：SmartAccess 画布编排设计 spec 与实施计划" -m "- 新增设计 spec：锚点发布契约、模板来源、画布 JSON、下发消息
- 新增实施计划"
```

- [x] **Step 2: 写失败的测试**

在 `backend/tests/test_smartaccess_routes.py` 末尾追加：

```python
def test_sync_device_stores_anchors_and_legacy_sync_keeps_them(
    fake_database,
    monkeypatch,
) -> None:
    """带锚点的同步写入锚点；旧版站端不带锚点的同步不覆盖；中文设备 ID 可读。"""
    monkeypatch.setattr(smartaccess, "get_database", lambda: fake_database)
    client = TestClient(app)
    device_id = "氟基-2236实验室-元能极片电阻仪-01"
    anchors = {
        "profile_id": device_id,
        "views": [{"view_id": "main", "anchors": [{"id": "开始按钮"}]}],
    }

    first = client.post(
        "/api/smartaccess/devices/sync",
        json={
            "device_id": device_id,
            "node_id": "pc-workstation",
            "name": "电阻仪",
            "window_title": "电阻仪",
            "published_by": "xiaoxu",
            "anchors_revision": "sha256:abc",
            "anchors": anchors,
        },
    )
    assert first.status_code == 200
    assert first.json()["anchors_revision"] == "sha256:abc"
    assert first.json()["anchors"] == anchors
    assert first.json()["anchors_updated_at"]

    legacy = client.post(
        "/api/smartaccess/devices/sync",
        json={"device_id": device_id, "node_id": "pc-workstation"},
    )
    assert legacy.status_code == 200
    assert "anchors" not in legacy.json()

    detail = client.get(f"/api/smartaccess/devices/{device_id}")
    assert detail.status_code == 200
    assert detail.json()["anchors"] == anchors
    assert detail.json()["anchors_revision"] == "sha256:abc"
    assert detail.json()["anchors_updated_at"]

    listing = client.get("/api/smartaccess/devices")
    assert listing.status_code == 200
    assert [item["device_id"] for item in listing.json()["items"]] == [device_id]

    missing = client.get("/api/smartaccess/devices/不存在的设备")
    assert missing.status_code == 404
```

- [x] **Step 3: 运行测试，确认失败**

```bash
cd /e/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_smartaccess_routes.py::test_sync_device_stores_anchors_and_legacy_sync_keeps_them -q
```

预期：FAIL。断言 `first.json()["anchors_revision"] == "sha256:abc"` 失败（响应里没有该字段），或 404。

- [x] **Step 4: 扩展设备同步请求模型并新增设备响应模型**

在 `backend/app/schemas/smartaccess.py` 中，把 `SmartAccessDeviceSyncRequest` 替换为下面的内容，并紧跟着新增三个模型（放在 `SmartAccessDeviceImageResponse` 之前）：

```python
class SmartAccessDeviceSyncRequest(BaseModel):
    """设备接入页同步到平台的仪器档案。"""

    device_id: str
    node_id: str
    name: str = ""
    window_title: str = ""
    published_by: str = "smartaccess"
    anchors_revision: str = ""
    anchors: dict[str, Any] | None = None


class SmartAccessDeviceItem(BaseModel):
    """SmartAccess 接入设备列表项。"""

    device_id: str
    node_id: str = ""
    name: str = ""
    window_title: str = ""
    anchors_revision: str = ""
    anchors_updated_at: str = ""
    updated_at: str = ""
    published_by: str = ""


class SmartAccessDeviceListResponse(BaseModel):
    """SmartAccess 接入设备列表响应。"""

    items: list[SmartAccessDeviceItem] = Field(default_factory=list)


class SmartAccessDeviceDetailResponse(SmartAccessDeviceItem):
    """SmartAccess 接入设备详情响应。"""

    anchors: dict[str, Any] | None = None
```

- [x] **Step 5: 扩展设备仓库**

把 `backend/app/repositories/smartaccess_device_repository.py` 里的 `upsert_device` 整个方法替换为下面两个方法（`get_device` 放在 `upsert_device` 之后、`list_devices` 之前）：

```python
    def upsert_device(
        self,
        device_id: str,
        node_id: str,
        *,
        name: str = "",
        window_title: str = "",
        published_by: str = "",
        anchors_revision: str = "",
        anchors: dict | None = None,
    ) -> dict:
        """保存或更新一台已同步设备。

        Args:
            device_id: 仪器设备 ID。
            node_id: 所属执行端 ID。
            name: 展示名称。
            window_title: 绑定的窗口标题。
            published_by: 执行端点击发布的登录用户名。
            anchors_revision: 锚点配置版本号。
            anchors: 锚点配置全量；为 None 时不改动已有锚点字段。

        Returns:
            设备记录。
        """
        record = {
            "device_id": device_id,
            "node_id": node_id,
            "name": name or device_id,
            "window_title": window_title,
            "published_by": published_by or "smartaccess",
            "updated_at": _now_text(),
        }
        if anchors is not None:
            record["anchors_revision"] = anchors_revision
            record["anchors"] = anchors
            record["anchors_updated_at"] = record["updated_at"]
        self._devices.update_one({"device_id": device_id}, {"$set": record}, upsert=True)
        return record

    def get_device(self, device_id: str) -> dict | None:
        """读取一台已同步设备。

        Args:
            device_id: 仪器设备 ID。

        Returns:
            设备记录，不存在时返回 None。
        """
        return self._devices.find_one({"device_id": device_id})
```

- [x] **Step 6: 更新同步路由并新增两个读接口**

在 `backend/app/api/routes/smartaccess.py` 顶部的 schema 导入列表里加入三个名字（按字母序插在 `SmartAccessDeviceImageResponse` 前面）：

```python
    SmartAccessDeviceDetailResponse,
    SmartAccessDeviceItem,
    SmartAccessDeviceListResponse,
```

把 `sync_device` 里调用仓库的那一段替换为：

```python
    record = repository.upsert_device(
        device_id,
        node_id,
        name=payload.name.strip(),
        window_title=payload.window_title.strip(),
        published_by=payload.published_by.strip() or "smartaccess",
        anchors_revision=payload.anchors_revision.strip(),
        anchors=payload.anchors,
    )
```

在 `sync_device` 函数之后、`upload_device_image` 之前插入两个路由：

```python
@router.get("/devices", response_model=SmartAccessDeviceListResponse)
def list_devices() -> SmartAccessDeviceListResponse:
    """列出 SmartAccess 接入的设备及其锚点发布状态。"""
    repository = SmartAccessDeviceRepository(get_database())
    records = sorted(
        repository.list_devices(),
        key=lambda item: str(item.get("name") or item.get("device_id") or ""),
    )
    return SmartAccessDeviceListResponse(
        items=[SmartAccessDeviceItem.model_validate(item) for item in records]
    )


@router.get("/devices/{device_id}", response_model=SmartAccessDeviceDetailResponse)
def get_device(device_id: str) -> SmartAccessDeviceDetailResponse:
    """读取一台 SmartAccess 接入的设备，含锚点配置。"""
    repository = SmartAccessDeviceRepository(get_database())
    record = repository.get_device(device_id)
    if record is None:
        raise HTTPException(status_code=404, detail="SmartAccess 设备不存在")
    return SmartAccessDeviceDetailResponse.model_validate(record)
```

- [x] **Step 7: 运行测试，确认通过**

```bash
cd /e/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_smartaccess_routes.py -q
```

预期：全部 PASS（原有用例不受影响）。

- [x] **Step 8: 提交**

```bash
cd /e/github_project/SpecLabOS && git add backend/app/schemas/smartaccess.py backend/app/repositories/smartaccess_device_repository.py backend/app/api/routes/smartaccess.py backend/tests/test_smartaccess_routes.py
git commit -m "设备同步支持锚点配置" -m "- 设备同步请求新增 anchors 与 anchors_revision，旧版站端不带字段时不覆盖已有锚点
- 新增设备列表与设备详情接口"
```

---

### Task 2: 画布数据模型与校验转换（纯函数）

**Files:**
- Create: `backend/app/schemas/smartaccess_canvas.py`
- Create: `backend/app/services/smartaccess_canvas_service.py`（本任务只写纯函数部分；服务类在任务 3 追加）
- Test: `backend/tests/test_smartaccess_canvas_service.py`

**Interfaces:**
- Consumes: 无
- Produces:
  - `CanvasGraph`、`CanvasNode`、`CanvasEdge`、`CanvasIssue`、`CanvasValidationResponse`、`CanvasValidateRequest`、`CanvasSaveRequest`（pydantic 模型）
  - `CanvasChainError(node_id: str, message: str)`
  - `chain_order(graph: CanvasGraph) -> list[CanvasNode]`（不含起止节点；不满足单链时抛 `CanvasChainError`）
  - `validate_graph(graph: CanvasGraph, device: dict) -> CanvasValidationResponse`
  - `graph_to_workflow(graph: CanvasGraph, *, template_id: str, template_version: str, author: str) -> dict`
  - `next_version(version: str) -> str`
  - `TEMPLATE_ID_PATTERN`、`TEMPLATE_VERSION_PATTERN`（任务 3 的保存接口使用）

- [x] **Step 1: 新建画布 Schema**

创建 `backend/app/schemas/smartaccess_canvas.py`：

```python
"""SmartAccess 画布编排 Schema。"""

from typing import Any, Literal

from pydantic import BaseModel, Field

CANVAS_FORMAT = "sa-canvas/v1"

CanvasNodeType = Literal[
    "start",
    "end",
    "click",
    "double_click",
    "type",
    "hotkey",
    "press_enter",
    "ocr",
    "wait",
]


class CanvasPosition(BaseModel):
    """画布节点坐标（画布像素）。"""

    x: float = 0
    y: float = 0


class CanvasNode(BaseModel):
    """画布节点；类型即动作，起止节点不带 data。"""

    id: str = Field(min_length=1)
    type: CanvasNodeType
    position: CanvasPosition = Field(default_factory=CanvasPosition)
    data: dict[str, Any] = Field(default_factory=dict)


class CanvasEdge(BaseModel):
    """画布连线。"""

    id: str = ""
    source: str = Field(min_length=1)
    target: str = Field(min_length=1)


class CanvasGraph(BaseModel):
    """画布 JSON 的持久化形状。"""

    format: Literal["sa-canvas/v1"] = CANVAS_FORMAT
    device_id: str = ""
    nodes: list[CanvasNode] = Field(default_factory=list)
    edges: list[CanvasEdge] = Field(default_factory=list)


class CanvasIssue(BaseModel):
    """一条校验问题。"""

    node_id: str = ""
    field: str = ""
    message: str


class CanvasValidationResponse(BaseModel):
    """画布校验结果。"""

    ok: bool
    issues: list[CanvasIssue] = Field(default_factory=list)
    warnings: list[CanvasIssue] = Field(default_factory=list)


class CanvasValidateRequest(BaseModel):
    """画布校验请求。"""

    device_id: str = Field(min_length=1)
    graph: CanvasGraph


class CanvasSaveRequest(BaseModel):
    """画布保存请求。"""

    template_id: str = Field(min_length=1)
    template_version: str = Field(min_length=1)
    device_id: str = Field(min_length=1)
    name: str = ""
    remark: str = ""
    graph: CanvasGraph
```

- [x] **Step 2: 写失败的测试**

创建 `backend/tests/test_smartaccess_canvas_service.py`：

```python
"""SmartAccess 画布校验与转换测试。"""

import pytest

from app.schemas.smartaccess_canvas import CanvasGraph
from app.services.smartaccess_canvas_service import (
    CanvasChainError,
    chain_order,
    graph_to_workflow,
    next_version,
    validate_graph,
)

DEVICE = {
    "device_id": "dev-1",
    "node_id": "pc-workstation",
    "anchors_revision": "sha256:a",
    "anchors": {
        "profile_id": "dev-1",
        "views": [
            {"view_id": "main", "anchors": [{"id": "开始按钮"}, {"id": "样品编号"}]},
            {"view_id": "detail", "anchors": [{"id": "状态栏"}]},
        ],
    },
}


def _node(node_id: str, node_type: str, **data) -> dict:
    """构造画布节点。"""
    node = {"id": node_id, "type": node_type, "position": {"x": 0, "y": 0}}
    if data:
        node["data"] = data
    return node


def _edge(source: str, target: str) -> dict:
    """构造画布连线。"""
    return {"id": f"{source}-{target}", "source": source, "target": target}


def _graph(nodes: list[dict], edges: list[dict]) -> CanvasGraph:
    """构造画布。"""
    return CanvasGraph.model_validate(
        {"device_id": "dev-1", "nodes": nodes, "edges": edges}
    )


def _valid_graph() -> CanvasGraph:
    """构造一条合法的单链画布。"""
    return _graph(
        [
            _node("n1", "start"),
            _node("n2", "click", viewId="main", anchorId="开始按钮"),
            _node("n3", "type", viewId="main", anchorId="样品编号", value="{input}"),
            _node(
                "n4",
                "ocr",
                viewId="detail",
                anchorId="状态栏",
                matchMode="contains",
                expectedText="Running",
            ),
            _node("n5", "wait", waitSeconds=2),
            _node("n6", "end"),
        ],
        [
            _edge("n1", "n2"),
            _edge("n2", "n3"),
            _edge("n3", "n4"),
            _edge("n4", "n5"),
            _edge("n5", "n6"),
        ],
    )


def test_chain_order_returns_action_nodes_in_order() -> None:
    """单链按顺序返回动作节点，不含起止节点。"""
    order = chain_order(_valid_graph())
    assert [node.id for node in order] == ["n2", "n3", "n4", "n5"]


@pytest.mark.parametrize(
    ("nodes", "edges", "node_id"),
    [
        ([_node("n1", "click", anchorId="开始按钮")], [], ""),  # 缺少起止节点
        (
            [_node("n1", "start"), _node("n2", "end"), _node("n3", "end")],
            [],
            "",
        ),
        (
            [
                _node("n1", "start"),
                _node("n2", "click", anchorId="开始按钮"),
                _node("n3", "click", anchorId="开始按钮"),
                _node("n4", "end"),
            ],
            [_edge("n1", "n2"), _edge("n1", "n3")],
            "n1",
        ),
        (
            [_node("n1", "start"), _node("n2", "click", anchorId="开始按钮"), _node("n3", "end")],
            [_edge("n1", "n2"), _edge("n3", "n2")],
            "n3",
        ),
        (
            [
                _node("n1", "start"),
                _node("n2", "click", anchorId="开始按钮"),
                _node("n3", "end"),
                _node("n4", "wait", waitSeconds=1),
            ],
            [_edge("n1", "n2"), _edge("n2", "n3")],
            "n4",
        ),
    ],
)
def test_chain_order_rejects_broken_chain(
    nodes: list[dict],
    edges: list[dict],
    node_id: str,
) -> None:
    """不是单链时抛错并指出节点。"""
    with pytest.raises(CanvasChainError) as exc_info:
        chain_order(_graph(nodes, edges))
    assert exc_info.value.node_id == node_id


def test_graph_to_workflow_matches_station_shape() -> None:
    """生成的工作流与站端发布的模板同形。"""
    workflow = graph_to_workflow(
        _valid_graph(),
        template_id="wf_demo",
        template_version="1.0.0",
        author="xiaoxu",
    )
    assert workflow["metadata"] == {
        "workflow_id": "wf_demo",
        "anchor_profile": "dev-1",
        "author": "xiaoxu",
        "lifecycle_state": "Published",
        "template_id": "wf_demo",
        "template_version": "1.0.0",
    }
    steps = workflow["steps"]
    assert [step["id"] for step in steps] == ["step_1", "step_2", "step_3", "step_4"]
    assert steps[0] == {
        "id": "step_1",
        "action": "click",
        "anchor_id": "开始按钮",
        "view_id": "main",
        "requires_confirmation": False,
        "wait_seconds": 1.0,
    }
    assert steps[1]["value"] == "{input}"
    assert steps[1]["input_mode"] == "free"
    assert "increment_rule" not in steps[1]
    assert steps[2] == {
        "id": "step_3",
        "action": "ocr",
        "anchor_id": "状态栏",
        "view_id": "detail",
        "requires_confirmation": False,
        "wait_seconds": 1.0,
        "match_mode": "contains",
        "expected_text": "Running",
        "expected_candidates": [],
        "timeout_seconds": 10.0,
        "poll_interval_seconds": 0.5,
    }
    assert steps[3] == {
        "id": "step_4",
        "action": "wait",
        "view_id": "main",
        "anchor_id": None,
        "wait_seconds": 2.0,
    }


def test_graph_to_workflow_keeps_increment_rule_and_hotkey() -> None:
    """递增规则与快捷键原样进入工作流。"""
    rule = {"pattern": "{date}-{counter:03d}", "start": 1, "cycle": False}
    graph = _graph(
        [
            _node("n1", "start"),
            _node(
                "n2",
                "type",
                anchorId="样品编号",
                value="",
                inputMode="incrementing",
                incrementRule=rule,
            ),
            _node("n3", "hotkey", anchorId="样品编号", value="ctrl+a"),
            _node("n4", "end"),
        ],
        [_edge("n1", "n2"), _edge("n2", "n3"), _edge("n3", "n4")],
    )
    steps = graph_to_workflow(
        graph, template_id="wf_x", template_version="1.0.0", author="a"
    )["steps"]
    assert steps[0]["input_mode"] == "incrementing"
    assert steps[0]["increment_rule"] == rule
    assert steps[1]["value"] == "ctrl+a"


def test_validate_graph_accepts_valid_chain() -> None:
    """合法画布没有问题。"""
    result = validate_graph(_valid_graph(), DEVICE)
    assert result.ok
    assert result.issues == []


def test_validate_graph_rejects_canvas_without_action_nodes() -> None:
    """起止直连、没有任何动作节点时判为不通过（站端对空步骤必拒）。"""
    graph = _graph(
        [_node("n1", "start"), _node("n2", "end")],
        [_edge("n1", "n2")],
    )
    result = validate_graph(graph, DEVICE)
    assert not result.ok
    assert "动作节点" in result.issues[0].message


def test_validate_graph_treats_top_level_anchors_as_main_view() -> None:
    """views 为空时顶层锚点属于 main 视图。"""
    device = {
        "device_id": "dev-1",
        "anchors": {"profile_id": "dev-1", "views": [], "anchors": [{"id": "按钮"}]},
    }
    graph = _graph(
        [
            _node("n1", "start"),
            _node("n2", "click", viewId="main", anchorId="按钮"),
            _node("n3", "end"),
        ],
        [_edge("n1", "n2"), _edge("n2", "n3")],
    )
    assert validate_graph(graph, device).ok


@pytest.mark.parametrize(
    ("data", "field"),
    [
        ({"viewId": "main", "anchorId": "不存在的锚点"}, "anchorId"),
        ({"viewId": "detail", "anchorId": "开始按钮"}, "anchorId"),
        ({"viewId": "main"}, "anchorId"),
    ],
)
def test_validate_graph_rejects_bad_anchor(data: dict, field: str) -> None:
    """锚点不存在、不在所选视图或缺失时报告问题。"""
    graph = _graph(
        [
            _node("n1", "start"),
            _node("n2", "click", **data),
            _node("n3", "end"),
        ],
        [_edge("n1", "n2"), _edge("n2", "n3")],
    )
    result = validate_graph(graph, DEVICE)
    assert not result.ok
    assert result.issues[0].node_id == "n2"
    assert result.issues[0].field == field


@pytest.mark.parametrize(
    ("node_type", "data", "field"),
    [
        ("type", {"anchorId": "样品编号", "value": ""}, "value"),
        ("hotkey", {"anchorId": "样品编号"}, "value"),
        ("ocr", {"anchorId": "状态栏", "matchMode": "contains"}, "expectedText"),
        ("ocr", {"anchorId": "状态栏", "matchMode": "regex", "expectedText": "("}, "expectedText"),
        ("wait", {"waitSeconds": 0}, "waitSeconds"),
        ("type", {"anchorId": "样品编号", "value": "a", "incrementRule": {"hack": 1}}, "incrementRule"),
    ],
)
def test_validate_graph_rejects_bad_fields(
    node_type: str,
    data: dict,
    field: str,
) -> None:
    """必填项缺失或取值非法时报告对应字段。"""
    graph = _graph(
        [_node("n1", "start"), _node("n2", node_type, **data), _node("n3", "end")],
        [_edge("n1", "n2"), _edge("n2", "n3")],
    )
    result = validate_graph(graph, DEVICE)
    assert not result.ok
    assert any(issue.field == field for issue in result.issues)


def test_validate_graph_reports_device_without_anchors() -> None:
    """设备未发布锚点配置时报告问题。"""
    graph = _graph(
        [_node("n1", "start"), _node("n2", "wait", waitSeconds=1), _node("n3", "end")],
        [_edge("n1", "n2"), _edge("n2", "n3")],
    )
    result = validate_graph(graph, {"device_id": "dev-1"})
    assert not result.ok
    assert "未发布锚点配置" in result.issues[0].message


def test_validate_graph_reports_chain_error_without_field_checks() -> None:
    """不是单链时只返回单链问题。"""
    graph = _graph(
        [
            _node("n1", "start"),
            _node("n2", "click"),
            _node("n3", "end"),
        ],
        [_edge("n1", "n2")],
    )
    result = validate_graph(graph, DEVICE)
    assert not result.ok
    assert len(result.issues) == 1
    assert result.issues[0].node_id == "n3"


@pytest.mark.parametrize(
    ("version", "expected"),
    [("1.0.0", "1.0.1"), ("2.5", "2.5.1"), ("v3", "v3.1"), ("1.9.9", "1.9.10")],
)
def test_next_version(version: str, expected: str) -> None:
    """三段数字版本升补丁号，其余追加 .1。"""
    assert next_version(version) == expected
```

- [x] **Step 3: 运行测试，确认失败**

```bash
cd /e/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_smartaccess_canvas_service.py -q
```

预期：收集阶段报 `ModuleNotFoundError: No module named 'app.services.smartaccess_canvas_service'`。

- [x] **Step 4: 实现校验与转换**

创建 `backend/app/services/smartaccess_canvas_service.py`：

```python
"""SmartAccess 画布编排：单链判定、校验与工作流转换。"""

import re
from typing import Any

from app.schemas.smartaccess_canvas import (
    CanvasGraph,
    CanvasIssue,
    CanvasNode,
    CanvasValidationResponse,
)

TEMPLATE_ID_PATTERN = re.compile(r"^[\w\-]{2,64}$")
TEMPLATE_VERSION_PATTERN = re.compile(r"^[A-Za-z0-9_.\-]{1,32}$")
MAX_SECONDS = 3600
OCR_MATCH_MODES = ("contains", "equals", "regex", "not_empty", "none")
INCREMENT_RULE_KEYS = (
    "pattern",
    "start",
    "width",
    "sequence_key",
    "date_format",
    "min_value",
    "max_value",
    "cycle",
)


class CanvasChainError(Exception):
    """画布不满足单链时抛出，附带出问题的节点 ID。"""

    def __init__(self, node_id: str, message: str) -> None:
        """初始化单链错误。

        Args:
            node_id: 出问题的画布节点 ID；与具体节点无关时为空串。
            message: 中文说明。
        """
        super().__init__(message)
        self.node_id = node_id
        self.message = message


def chain_order(graph: CanvasGraph) -> list[CanvasNode]:
    """返回单链上的动作节点（不含起止节点）。

    Args:
        graph: 画布。

    Returns:
        按执行顺序排列的动作节点。

    Raises:
        CanvasChainError: 画布不是从开始到结束的一条线。
    """
    nodes = {node.id: node for node in graph.nodes}
    if len(nodes) != len(graph.nodes):
        seen: set[str] = set()
        duplicate = ""
        for node in graph.nodes:
            if node.id in seen:
                duplicate = node.id
                break
            seen.add(node.id)
        raise CanvasChainError(duplicate, "节点 ID 重复")
    starts = [node for node in graph.nodes if node.type == "start"]
    ends = [node for node in graph.nodes if node.type == "end"]
    if len(starts) != 1:
        raise CanvasChainError("", "画布必须恰好有一个开始节点")
    if len(ends) != 1:
        raise CanvasChainError("", "画布必须恰好有一个结束节点")
    outgoing: dict[str, list[str]] = {}
    incoming: dict[str, list[str]] = {}
    for edge in graph.edges:
        if edge.source not in nodes or edge.target not in nodes:
            raise CanvasChainError(edge.source, "连线引用了不存在的节点")
        outgoing.setdefault(edge.source, []).append(edge.target)
        incoming.setdefault(edge.target, []).append(edge.source)
    start = starts[0]
    end = ends[0]
    if incoming.get(start.id):
        raise CanvasChainError(start.id, "不能连线进入开始节点")
    if outgoing.get(end.id):
        raise CanvasChainError(end.id, "不能从结束节点连出")
    if len(outgoing.get(start.id, [])) != 1:
        raise CanvasChainError(start.id, "开始节点必须连出一条线")
    if len(incoming.get(end.id, [])) != 1:
        raise CanvasChainError(end.id, "结束节点必须连入一条线")
    for node in graph.nodes:
        if node.type in ("start", "end"):
            continue
        if len(incoming.get(node.id, [])) != 1:
            raise CanvasChainError(node.id, "每个动作节点必须有且只有一条入线")
        if len(outgoing.get(node.id, [])) != 1:
            raise CanvasChainError(node.id, "每个动作节点必须有且只有一条出线")
    order: list[CanvasNode] = []
    visited = {start.id}
    current = start
    while True:
        if current.type == "end":
            break
        next_id = outgoing[current.id][0]
        if next_id in visited:
            raise CanvasChainError(next_id, "画布中存在环")
        visited.add(next_id)
        current = nodes[next_id]
        if current.type != "end":
            order.append(current)
    if len(visited) != len(nodes):
        orphan = next(node.id for node in graph.nodes if node.id not in visited)
        raise CanvasChainError(orphan, "存在未连入主链的节点")
    return order


def validate_graph(graph: CanvasGraph, device: dict) -> CanvasValidationResponse:
    """校验画布能否转换成该设备可执行的工作流。

    Args:
        graph: 画布。
        device: 平台上的 SmartAccess 设备记录，含已发布的锚点配置。

    Returns:
        校验结果；单链不满足时只返回单链问题。
    """
    try:
        order = chain_order(graph)
    except CanvasChainError as exc:
        return CanvasValidationResponse(
            ok=False,
            issues=[CanvasIssue(node_id=exc.node_id, message=exc.message)],
        )
    if not order:
        return CanvasValidationResponse(
            ok=False,
            issues=[CanvasIssue(message="画布上还没有动作节点，请至少添加一个动作")],
        )
    anchors = device.get("anchors") or None
    if not anchors or not _has_any_anchor(anchors):
        return CanvasValidationResponse(
            ok=False,
            issues=[
                CanvasIssue(message="该设备未发布锚点配置，请在 SmartAccess 站端重新发布")
            ],
        )
    issues: list[CanvasIssue] = []
    for node in order:
        issues.extend(_validate_node(node, anchors))
    return CanvasValidationResponse(ok=not issues, issues=issues)


def graph_to_workflow(
    graph: CanvasGraph,
    *,
    template_id: str,
    template_version: str,
    author: str,
) -> dict:
    """把画布转换成与站端模板同形的工作流字典。

    Args:
        graph: 画布。
        template_id: 模板 ID。
        template_version: 模板版本。
        author: 创建人。

    Returns:
        工作流字典，可直接作为模板记录的 workflow 字段。

    Raises:
        CanvasChainError: 画布不是单链。
    """
    steps = [
        _step_from_node(node, index)
        for index, node in enumerate(chain_order(graph), start=1)
    ]
    return {
        "metadata": {
            "workflow_id": template_id,
            "anchor_profile": graph.device_id,
            "author": author,
            "lifecycle_state": "Published",
            "template_id": template_id,
            "template_version": template_version,
        },
        "steps": steps,
    }


def next_version(version: str) -> str:
    """计算建议的下一个版本。

    Args:
        version: 当前版本。

    Returns:
        三段数字版本升补丁号；其余在末尾追加 ``.1``。
    """
    parts = version.split(".")
    if len(parts) == 3 and all(part.isdigit() for part in parts):
        parts[2] = str(int(parts[2]) + 1)
        return ".".join(parts)
    return f"{version}.1"


def _has_any_anchor(anchors: dict) -> bool:
    """判断锚点配置里是否至少有一个锚点。"""
    return bool(_anchors_for_view(anchors, "main") or anchors.get("views"))


def _anchors_for_view(anchors: dict, view_id: str) -> list[dict]:
    """返回指定视图下的锚点列表。

    Args:
        anchors: 锚点配置。
        view_id: 视图 ID。

    Returns:
        该视图的锚点字典列表；视图不存在时为空列表。
    """
    views = anchors.get("views") or []
    for view in views:
        if str(view.get("view_id") or "") == view_id:
            return [item for item in (view.get("anchors") or []) if isinstance(item, dict)]
    if not views and view_id == "main":
        return [item for item in (anchors.get("anchors") or []) if isinstance(item, dict)]
    return []


def _validate_node(node: CanvasNode, anchors: dict) -> list[CanvasIssue]:
    """校验一个动作节点。

    Args:
        node: 动作节点。
        anchors: 锚点配置。

    Returns:
        问题列表；没有问题时为空列表。
    """
    data = node.data or {}
    issues: list[CanvasIssue] = []
    wait_seconds = _to_number(data.get("waitSeconds"), 1.0)
    if node.type == "wait":
        if wait_seconds <= 0 or wait_seconds > MAX_SECONDS:
            issues.append(
                CanvasIssue(
                    node_id=node.id,
                    field="waitSeconds",
                    message="等待时长需大于 0 且不超过 3600 秒",
                )
            )
        return issues
    view_id = str(data.get("viewId") or "main")
    anchor_id = str(data.get("anchorId") or "")
    if not anchor_id:
        issues.append(CanvasIssue(node_id=node.id, field="anchorId", message="请选择锚点"))
    elif anchor_id not in {
        str(item.get("id") or "") for item in _anchors_for_view(anchors, view_id)
    }:
        issues.append(
            CanvasIssue(
                node_id=node.id,
                field="anchorId",
                message=f"锚点「{anchor_id}」不在视图「{view_id}」中，设备锚点可能已更新",
            )
        )
    if wait_seconds < 0 or wait_seconds > MAX_SECONDS:
        issues.append(CanvasIssue(node_id=node.id, field="waitSeconds", message="动作后等待需在 0 到 3600 秒之间"))
    if node.type == "hotkey" and not str(data.get("value") or "").strip():
        issues.append(CanvasIssue(node_id=node.id, field="value", message="请填写快捷键"))
    if node.type == "type":
        input_mode = str(data.get("inputMode") or "free")
        # 递增式输入的值由规则在运行时生成，不要求填写输入值。
        if input_mode != "incrementing" and not str(data.get("value") or "").strip():
            issues.append(
                CanvasIssue(node_id=node.id, field="value", message="请填写输入值")
            )
        issues.extend(_validate_type_node(node, data))
    if node.type == "ocr":
        issues.extend(_validate_ocr_node(node, data))
    return issues


def _validate_type_node(node: CanvasNode, data: dict) -> list[CanvasIssue]:
    """校验输入节点的输入模式与递增规则。"""
    issues: list[CanvasIssue] = []
    input_mode = str(data.get("inputMode") or "free")
    if input_mode not in ("free", "incrementing"):
        issues.append(CanvasIssue(node_id=node.id, field="inputMode", message="输入模式只能是自由输入或递增式"))
    rule = data.get("incrementRule")
    if isinstance(rule, dict):
        unknown = [key for key in rule if key not in INCREMENT_RULE_KEYS]
        if unknown:
            issues.append(
                CanvasIssue(
                    node_id=node.id,
                    field="incrementRule",
                    message="递增规则含不支持的字段：" + "、".join(sorted(unknown)),
                )
            )
    return issues


def _validate_ocr_node(node: CanvasNode, data: dict) -> list[CanvasIssue]:
    """校验 OCR 节点。"""
    issues: list[CanvasIssue] = []
    match_mode = str(data.get("matchMode") or "not_empty")
    if match_mode not in OCR_MATCH_MODES:
        issues.append(CanvasIssue(node_id=node.id, field="matchMode", message="匹配方式不合法"))
        return issues
    expected = str(data.get("expectedText") or "")
    if match_mode in ("contains", "equals", "regex") and not expected.strip():
        issues.append(CanvasIssue(node_id=node.id, field="expectedText", message="该匹配方式下期望文本必填"))
    if match_mode == "regex" and expected.strip():
        try:
            re.compile(expected)
        except re.error as exc:
            issues.append(
                CanvasIssue(node_id=node.id, field="expectedText", message=f"正则不可编译：{exc}")
            )
    timeout = _to_number(data.get("timeoutSeconds"), 10.0)
    poll = _to_number(data.get("pollIntervalSeconds"), 0.5)
    if timeout < 0 or timeout > MAX_SECONDS:
        issues.append(CanvasIssue(node_id=node.id, field="timeoutSeconds", message="超时需在 0 到 3600 秒之间"))
    if poll < 0.1:
        issues.append(CanvasIssue(node_id=node.id, field="pollIntervalSeconds", message="轮询间隔不能小于 0.1 秒"))
    return issues


def _step_from_node(node: CanvasNode, index: int) -> dict:
    """把一个动作节点转换成工作流步骤。

    Args:
        node: 动作节点。
        index: 链路序号，从 1 开始。

    Returns:
        工作流步骤字典，只包含该动作用的字段。
    """
    data = node.data or {}
    step: dict[str, Any] = {"id": f"step_{index}", "action": node.type}
    wait_seconds = _to_number(data.get("waitSeconds"), 1.0)
    if node.type == "wait":
        step["view_id"] = "main"
        step["anchor_id"] = None
        step["wait_seconds"] = wait_seconds
        return step
    step["anchor_id"] = str(data.get("anchorId") or "")
    step["view_id"] = str(data.get("viewId") or "main")
    step["requires_confirmation"] = bool(data.get("requiresConfirmation", False))
    step["wait_seconds"] = wait_seconds
    if node.type == "type":
        step["value"] = str(data.get("value") or "")
        step["input_mode"] = str(data.get("inputMode") or "free")
        rule = data.get("incrementRule")
        if step["input_mode"] == "incrementing" and isinstance(rule, dict):
            step["increment_rule"] = dict(rule)
    elif node.type == "hotkey":
        step["value"] = str(data.get("value") or "")
    elif node.type == "ocr":
        step["match_mode"] = str(data.get("matchMode") or "not_empty")
        expected = data.get("expectedText")
        step["expected_text"] = str(expected) if expected not in (None, "") else None
        step["expected_candidates"] = [
            str(item) for item in (data.get("expectedCandidates") or [])
        ]
        step["timeout_seconds"] = _to_number(data.get("timeoutSeconds"), 10.0)
        step["poll_interval_seconds"] = _to_number(data.get("pollIntervalSeconds"), 0.5)
    return step


def _to_number(value: Any, default: float) -> float:
    """把画布里的数值转成 float，无法转换时取默认值。"""
    try:
        return float(value)
    except (TypeError, ValueError):
        return default
```

- [x] **Step 5: 运行测试，确认通过**

```bash
cd /e/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_smartaccess_canvas_service.py -q
```

预期：全部 PASS。

- [x] **Step 6: 提交**

```bash
cd /e/github_project/SpecLabOS && git add backend/app/schemas/smartaccess_canvas.py backend/app/services/smartaccess_canvas_service.py backend/tests/test_smartaccess_canvas_service.py
git commit -m "画布编排：单链判定、校验与工作流转换" -m "- 新增画布 Schema（sa-canvas/v1）与校验、保存请求模型
- 新增纯函数：单链判定、按设备锚点校验、转换成与站端模板同形的工作流
- 校验规则与站端 validate_workflow_against_anchors 对齐"
```

---

### Task 3: 画布接口与模板扩展

**Files:**
- Modify: `backend/app/schemas/smartaccess.py`（`SmartAccessTemplateItem`、`SmartAccessTemplateDetailResponse`、`SmartAccessRunItem`）
- Modify: `backend/app/repositories/smartaccess_repository.py`（新增异常类、`insert_template`；`list_templates` 加 `source`；`create_run` 加 `template_source`）
- Modify: `backend/app/services/smartaccess_service.py`（构造函数、`list_templates`、`get_template`、`create_run`、`list_runs`、`get_run`）
- Modify: `backend/app/services/smartaccess_canvas_service.py`（导入区，追加服务类）
- Create: `backend/app/api/routes/smartaccess_canvas.py`
- Modify: `backend/app/api/routes/smartaccess.py`（`list_templates`）
- Modify: `backend/app/runtime.py`（`get_smartaccess_service`，新增 `get_smartaccess_canvas_service`）
- Modify: `backend/app/api/app_factory.py`（挂载新路由）
- Test: `backend/tests/test_smartaccess_routes.py`、`backend/tests/test_smartaccess_service.py`

**Interfaces:**
- Consumes: 任务 1 的 `SmartAccessDeviceRepository.get_device`；任务 2 的 `validate_graph`、`graph_to_workflow`、`next_version`、两个正则、`CanvasGraph`
- Produces:
  - `POST /api/smartaccess/canvas/validate`，请求 `{device_id, graph}`，返回 `{ok, issues: [{node_id, field, message}], warnings}`
  - `POST /api/smartaccess/canvas/save`，请求 `{template_id, template_version, device_id, name, remark, graph}`，返回模板详情；标识不合法 400、校验不通过 422、版本已存在 409（`detail` 为 `{message, next_version}`）
  - 模板列表项多 `source`、`remark`、`stale`；详情多 `layout`；列表接口多 `source` 过滤参数
  - 运行列表与详情多 `template_source`
  - `SmartAccessCanvasService(template_repository, device_repository).validate(device_id, graph)`、`.save(payload, author) -> dict`
  - `SmartAccessRepository.insert_template(record) -> dict`
  - `run.requested` 消息多 `expires_at`

- [x] **Step 1: 写失败的路由测试**

在 `backend/tests/test_smartaccess_routes.py` 顶部的导入区补三行：

```python
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from app.repositories.data_asset_repository import DataAssetRepository
from app.repositories.smartaccess_device_repository import SmartAccessDeviceRepository
from app.repositories.smartaccess_repository import SmartAccessRepository
from app.services.smartaccess_service import SmartAccessService
```

在文件末尾追加：

```python
class _RecordingPublisher:
    """记录下发消息的测试发布器。"""

    def __init__(self) -> None:
        """初始化消息列表。"""
        self.messages = []

    def publish_run_requested(self, payload: dict) -> None:
        """记录运行请求消息。

        Args:
            payload: 运行请求消息。
        """
        self.messages.append(payload)


def _canvas_graph() -> dict:
    """构造一条含一个单击节点的画布。"""
    return {
        "format": "sa-canvas/v1",
        "device_id": "dev-1",
        "nodes": [
            {"id": "n1", "type": "start", "position": {"x": 0, "y": 0}},
            {
                "id": "n2",
                "type": "click",
                "position": {"x": 300, "y": 0},
                "data": {
                    "viewId": "main",
                    "anchorId": "开始按钮",
                    "waitSeconds": 1,
                    "requiresConfirmation": False,
                },
            },
            {"id": "n3", "type": "end", "position": {"x": 600, "y": 0}},
        ],
        "edges": [
            {"id": "e1", "source": "n1", "target": "n2"},
            {"id": "e2", "source": "n2", "target": "n3"},
        ],
    }


def _sync_device(client: TestClient, anchors_revision: str = "sha256:a") -> None:
    """同步一台带锚点配置的设备。"""
    response = client.post(
        "/api/smartaccess/devices/sync",
        json={
            "device_id": "dev-1",
            "node_id": "pc-workstation",
            "name": "设备一",
            "anchors_revision": anchors_revision,
            "anchors": {
                "profile_id": "dev-1",
                "views": [{"view_id": "main", "anchors": [{"id": "开始按钮"}]}],
            },
        },
    )
    assert response.status_code == 200, response.text


def _install_canvas_and_template_services(
    fake_database,
    monkeypatch,
) -> _RecordingPublisher:
    """让画布与模板接口都使用测试数据库。

    Args:
        fake_database: mongomock 测试数据库。
        monkeypatch: pytest monkeypatch 夹具。

    Returns:
        记录下发消息的发布器。
    """
    from app.api.routes import smartaccess_canvas
    from app.services.smartaccess_canvas_service import SmartAccessCanvasService

    canvas_service = SmartAccessCanvasService(
        template_repository=SmartAccessRepository(fake_database),
        device_repository=SmartAccessDeviceRepository(fake_database),
    )
    monkeypatch.setattr(
        smartaccess_canvas,
        "get_smartaccess_canvas_service",
        lambda: canvas_service,
    )
    publisher = _RecordingPublisher()
    template_service = SmartAccessService(
        repository=SmartAccessRepository(fake_database),
        publisher=publisher,
        data_repository=DataAssetRepository(fake_database),
        device_repository=SmartAccessDeviceRepository(fake_database),
    )
    monkeypatch.setattr(smartaccess, "get_smartaccess_service", lambda: template_service)
    monkeypatch.setattr(smartaccess, "get_database", lambda: fake_database)
    return publisher


def test_canvas_validate_reports_anchor_issues(fake_database, monkeypatch) -> None:
    """校验接口按设备锚点报告问题，且不落库。"""
    _install_canvas_and_template_services(fake_database, monkeypatch)
    client = TestClient(app)
    _sync_device(client)

    ok = client.post(
        "/api/smartaccess/canvas/validate",
        json={"device_id": "dev-1", "graph": _canvas_graph()},
    )
    assert ok.status_code == 200
    assert ok.json()["ok"] is True

    broken = _canvas_graph()
    broken["nodes"][1]["data"]["anchorId"] = "不存在的锚点"
    bad = client.post(
        "/api/smartaccess/canvas/validate",
        json={"device_id": "dev-1", "graph": broken},
    )
    assert bad.status_code == 200
    assert bad.json()["ok"] is False
    assert bad.json()["issues"][0]["node_id"] == "n2"
    assert bad.json()["issues"][0]["field"] == "anchorId"
    assert client.get("/api/smartaccess/templates").json()["items"] == []


def test_canvas_save_creates_web_template_and_dispatch_uses_it(
    fake_database,
    monkeypatch,
) -> None:
    """保存云端模板后来源为 web 并带布局；版本冲突返回 409；下发沿用 create_run。"""
    publisher = _install_canvas_and_template_services(fake_database, monkeypatch)
    client = TestClient(app)
    _sync_device(client)
    save_payload = {
        "template_id": "wf_画布测试",
        "template_version": "1.0.0",
        "device_id": "dev-1",
        "name": "画布测试",
        "remark": "首版",
        "graph": _canvas_graph(),
    }

    saved = client.post("/api/smartaccess/canvas/save", json=save_payload)
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["source"] == "web"
    assert body["remark"] == "首版"
    assert body["stale"] is False
    assert body["source_device_id"] == "pc-workstation"
    assert body["anchor_profile"] == "dev-1"
    assert body["layout"]["format"] == "sa-canvas/v1"
    assert body["workflow"]["steps"] == [
        {
            "id": "step_1",
            "action": "click",
            "anchor_id": "开始按钮",
            "view_id": "main",
            "requires_confirmation": False,
            "wait_seconds": 1.0,
        }
    ]

    conflict = client.post("/api/smartaccess/canvas/save", json=save_payload)
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["next_version"] == "1.0.1"

    listed = client.get(
        "/api/smartaccess/templates", params={"source": "web"}
    ).json()["items"]
    assert [item["template_id"] for item in listed] == ["wf_画布测试"]
    assert listed[0]["source"] == "web"
    assert "layout" not in listed[0]

    detail = client.get(
        f"/api/smartaccess/templates/{quote('wf_画布测试')}/versions/1.0.0",
        params={"source_device_id": "pc-workstation"},
    ).json()
    assert detail["layout"]["nodes"][1]["type"] == "click"

    created = client.post(
        "/api/smartaccess/runs",
        json={
            "template_id": "wf_画布测试",
            "template_version": "1.0.0",
            "smartaccess_node_id": "pc-workstation",
            "target_device_id": "dev-1",
            "requested_by": "web",
        },
    )
    assert created.status_code == 200, created.text
    message = publisher.messages[-1]
    assert message["type"] == "run.requested"
    assert message["workflow"] == body["workflow"]
    expires_at = datetime.fromisoformat(message["expires_at"])
    assert expires_at.tzinfo is not None
    assert (
        timedelta(0)
        < expires_at - datetime.now(timezone.utc)
        <= timedelta(seconds=1805)
    )
    assert client.get("/api/smartaccess/runs").json()["items"][0][
        "template_source"
    ] == "web"


def test_canvas_template_marked_stale_after_device_republish(
    fake_database,
    monkeypatch,
) -> None:
    """设备锚点版本变化后，引用旧版本的云端模板标为待复核。"""
    _install_canvas_and_template_services(fake_database, monkeypatch)
    client = TestClient(app)
    _sync_device(client)
    client.post(
        "/api/smartaccess/canvas/save",
        json={
            "template_id": "wf_待复核",
            "template_version": "1.0.0",
            "device_id": "dev-1",
            "graph": _canvas_graph(),
        },
    )

    _sync_device(client, anchors_revision="sha256:b")
    items = client.get("/api/smartaccess/templates").json()["items"]
    assert items[0]["stale"] is True


@pytest.mark.parametrize(
    ("template_id", "template_version"),
    [
        ("../evil", "1.0.0"),
        ("a/b", "1.0.0"),
        ("a\\b", "1.0.0"),
        ("wf", "1 0"),
        ("w", "1.0.0"),
    ],
)
def test_canvas_save_rejects_unsafe_identifiers(
    fake_database,
    fake_smartaccess_service,
    monkeypatch,
    template_id: str,
    template_version: str,
) -> None:
    """模板 ID 或版本不合法时返回 400，且不落库。"""
    from app.api.routes import smartaccess_canvas
    from app.services.smartaccess_canvas_service import SmartAccessCanvasService

    canvas_service = SmartAccessCanvasService(
        template_repository=SmartAccessRepository(fake_database),
        device_repository=SmartAccessDeviceRepository(fake_database),
    )
    monkeypatch.setattr(
        smartaccess_canvas, "get_smartaccess_canvas_service", lambda: canvas_service
    )
    monkeypatch.setattr(smartaccess, "get_database", lambda: fake_database)
    client = TestClient(app)
    _sync_device(client)

    response = client.post(
        "/api/smartaccess/canvas/save",
        json={
            "template_id": template_id,
            "template_version": template_version,
            "device_id": "dev-1",
            "graph": _canvas_graph(),
        },
    )
    assert response.status_code == 400
    assert client.get("/api/smartaccess/templates").json()["items"] == []
```

- [x] **Step 2: 写失败的服务测试**

在 `backend/tests/test_smartaccess_service.py` 顶部导入区补两行：

```python
from datetime import datetime, timedelta, timezone

from app.core.config import get_settings
```

在文件末尾追加：

```python
def test_create_run_message_carries_expiry_and_run_carries_template_source(
    fake_database,
) -> None:
    """下发消息带 expires_at；运行记录与列表带模板来源。"""
    settings = get_settings().smartaccess
    repository = SmartAccessRepository(fake_database)
    publisher = FakePublisher()
    service = SmartAccessService(
        repository=repository,
        publisher=publisher,
        data_repository=DataAssetRepository(fake_database),
    )
    now = datetime.now(timezone.utc).isoformat()
    repository.insert_template(
        {
            "template_id": "tpl_web",
            "template_version": "1.0.0",
            "workflow_id": "tpl_web",
            "name": "云端模板",
            "description": "",
            "anchor_profile": "dev-1",
            "source_device_id": "pc-1",
            "source": "web",
            "status": "published",
            "step_count": 1,
            "workflow": _workflow_payload(),
            "published_by": "xiaoxu",
            "created_by": "xiaoxu",
            "published_at": now,
            "updated_at": now,
            "anchors_revision": "sha256:a",
        }
    )

    before = datetime.now(timezone.utc)
    run = service.create_run(
        SmartAccessRunCreateRequest(
            template_id="tpl_web",
            template_version="1.0.0",
            smartaccess_node_id="pc-1",
            target_device_id="dev-1",
        )
    )

    message = publisher.messages[-1]
    expires_at = datetime.fromisoformat(message["expires_at"])
    assert expires_at.tzinfo is not None
    assert (
        timedelta(0)
        < expires_at - before
        <= timedelta(seconds=settings.queued_timeout_seconds + 5)
    )
    assert run["template_source"] == "web"
    assert service.get_run(run["run_id"])["template_source"] == "web"
    assert service.list_runs()[0]["template_source"] == "web"
```

- [x] **Step 3: 运行测试，确认失败**

```bash
cd /e/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_smartaccess_routes.py tests/test_smartaccess_service.py -q
```

预期：新增用例 FAIL（`insert_template` 不存在、`/api/smartaccess/canvas/*` 404、`expires_at` 缺失），原有用例 PASS。

- [x] **Step 4: 扩展模板与运行的数据模型**

在 `backend/app/schemas/smartaccess.py` 中做三处修改。

把 `SmartAccessTemplateItem` 与 `SmartAccessTemplateDetailResponse` 替换为：

```python
class SmartAccessTemplateItem(BaseModel):
    """SmartAccess 模板列表项。"""

    template_id: str
    template_version: str
    workflow_id: str = ""
    name: str = ""
    anchor_profile: str = ""
    source_device_id: str = ""
    source: str = "smartaccess"
    status: str = "published"
    remark: str = ""
    stale: bool = False
    step_count: int = 0
    published_by: str = ""
    published_at: str = ""
    updated_at: str = ""


class SmartAccessTemplateListResponse(BaseModel):
    """SmartAccess 模板列表响应。"""

    items: list[SmartAccessTemplateItem] = Field(default_factory=list)


class SmartAccessTemplateDetailResponse(SmartAccessTemplateItem):
    """SmartAccess 模板详情响应。"""

    description: str = ""
    layout: dict[str, Any] | None = None
    workflow: dict[str, Any] = Field(default_factory=dict)
```

给 `SmartAccessRunItem` 在 `source` 字段之后加一行：

```python
    template_source: str = "smartaccess"
```

- [x] **Step 5: 扩展模板仓储**

在 `backend/app/repositories/smartaccess_repository.py` 的 `SmartAccessRunNotFoundError` 之后新增：

```python
class SmartAccessTemplateVersionExists(Exception):
    """SmartAccess 模板版本已存在。"""
```

把 `list_templates` 的签名与查询条件改为（其余不变）：

```python
    def list_templates(
        self,
        keyword: str | None = None,
        device_id: str | None = None,
        source_device_id: str | None = None,
        status: str | None = None,
        source: str | None = None,
    ) -> list[dict]:
        """查询 SmartAccess 模板列表。

        Args:
            keyword: 搜索关键字。
            device_id: 兼容旧参数，按锚点配置过滤。
            source_device_id: 发布模板的 SmartAccess 执行端 ID。
            status: 模板状态。
            source: 模板来源，smartaccess 为站端发布，web 为云端创建。

        Returns:
            模板记录列表。
        """
        query: dict = {}
        if status:
            query["status"] = status
        if source:
            query["source"] = source
        if device_id:
            query["anchor_profile"] = device_id
        if source_device_id:
            query["source_device_id"] = source_device_id
        records = list(self._templates.find(query).sort("updated_at", -1))
```

在 `publish_template` 之后、`list_templates` 之前新增：

```python
    def insert_template(self, record: dict) -> dict:
        """插入一条不可覆盖的模板记录（云端创建的模板）。

        Args:
            record: 模板记录。

        Returns:
            入库后的模板记录。

        Raises:
            SmartAccessTemplateVersionExists: 同一模板 ID、版本与执行端的记录已存在。
        """
        query = {
            "template_id": record["template_id"],
            "template_version": record["template_version"],
            "source_device_id": record["source_device_id"],
        }
        if self._templates.find_one(query) is not None:
            raise SmartAccessTemplateVersionExists(
                f"{record['template_id']}@{record['template_version']} 已存在"
            )
        self._templates.insert_one(dict(record))
        return dict(record)
```

在 `create_run` 的 `record` 字典里，把 `"requested_by": payload.requested_by,` 之后加一行：

```python
            "template_source": template.get("source") or "smartaccess",
```

- [x] **Step 6: 扩展 SmartAccess 服务**

在 `backend/app/services/smartaccess_service.py` 做以下修改。

导入区加一行：

```python
from app.repositories.smartaccess_device_repository import SmartAccessDeviceRepository
```

`__init__` 增加 `device_repository` 参数并保存（放在 `data_repository` 之后）：

```python
    def __init__(
        self,
        repository: SmartAccessRepository,
        publisher,
        data_repository: DataAssetRepository | None = None,
        device_repository: SmartAccessDeviceRepository | None = None,
    ) -> None:
        """初始化服务。

        Args:
            repository: SmartAccess 仓储。
            publisher: SmartAccess MQ 发布器。
            data_repository: SmartDataHub 数据资产仓储，用于任务数据结果关联。
            device_repository: SmartAccess 设备仓储，用于判断模板是否待复核。
        """
        self._repository = repository
        self._publisher = publisher
        self._data_repository = data_repository
        self._device_repository = device_repository
```

把 `list_templates` 与 `get_template` 两个方法替换为：

```python
    def list_templates(
        self,
        keyword: str | None = None,
        device_id: str | None = None,
        source_device_id: str | None = None,
        status: str | None = None,
        source: str | None = None,
    ) -> list[dict]:
        """查询模板列表。

        Args:
            keyword: 搜索关键字。
            device_id: 兼容旧参数，按锚点配置 ID 过滤。
            source_device_id: 发布模板的 SmartAccess 执行端 ID。
            status: 模板状态。
            source: 模板来源，smartaccess 为站端发布，web 为云端创建。

        Returns:
            模板列表，不带画布布局。
        """
        records = self._repository.list_templates(
            keyword,
            device_id,
            source_device_id,
            status,
            source,
        )
        return [self._present_template(dict(item), include_layout=False) for item in records]

    def get_template(
        self,
        template_id: str,
        template_version: str,
        source_device_id: str | None = None,
    ) -> dict:
        """读取模板详情。

        Args:
            template_id: 模板 ID。
            template_version: 模板版本。
            source_device_id: 发布模板的执行端 ID；提供时优先匹配该执行端的记录。

        Returns:
            模板记录，含画布布局。

        Raises:
            HTTPException: 模板不存在时抛出。
        """
        template = self._repository.get_template(
            template_id,
            template_version,
            source_device_id,
        )
        if template is None:
            raise HTTPException(status_code=404, detail="SmartAccess 模板不存在")
        return self._present_template(template, include_layout=True)
```

`create_run` 里发给 MQ 的字典，在 `"requested_at": run["requested_at"],` 之后加一行：

```python
                "expires_at": self._expires_at(),
```

`list_runs` 返回字典里，把 `"source": "smartaccess",` 之后加一行：

```python
                "template_source": item.get("template_source") or "smartaccess",
```

`get_run` 的 `detail` 字典里，把 `"source": "smartaccess",` 之后加一行：

```python
            "template_source": record.get("template_source") or "smartaccess",
```

在类的最后（`_append_timeout_event` 等私有方法之后）追加三个私有方法：

```python
    def _present_template(self, template: dict, *, include_layout: bool) -> dict:
        """整理模板记录的展示字段。

        Args:
            template: 模板记录。
            include_layout: 是否保留画布布局。

        Returns:
            补齐 source、stale 并格式化发布时间的模板记录。
        """
        template.setdefault("source", "smartaccess")
        template["stale"] = self._is_stale(template)
        template["published_at"] = format_datetime(template.get("published_at"))
        if not include_layout:
            template.pop("layout", None)
        return template

    def _is_stale(self, template: dict) -> bool:
        """判断模板引用的锚点版本是否已被设备的新发布取代。

        Args:
            template: 模板记录。

        Returns:
            模板与设备都记录了锚点版本且不相等时为 True。
        """
        if self._device_repository is None:
            return False
        template_revision = str(template.get("anchors_revision") or "")
        if not template_revision:
            return False
        device = self._device_repository.get_device(
            str(template.get("anchor_profile") or "")
        )
        device_revision = str((device or {}).get("anchors_revision") or "")
        return bool(device_revision and device_revision != template_revision)

    def _expires_at(self) -> str:
        """计算下发消息的过期时间。

        Returns:
            当前时间加排队超时后的带时区 ISO 8601 文本。
        """
        timeout = int(get_settings().smartaccess.queued_timeout_seconds)
        moment = datetime.now(timezone.utc) + timedelta(seconds=timeout)
        return moment.isoformat()
```

- [x] **Step 7: 追加画布服务类**

把 `backend/app/services/smartaccess_canvas_service.py` 顶部的导入区替换为：

```python
def _now_text() -> str:
    """返回当前 UTC ISO 时间文本。

    Returns:
        当前时间文本。
    """
    return datetime.now(timezone.utc).isoformat()


class SmartAccessCanvasService:
    """画布编排的校验与保存服务。"""

    def __init__(
        self,
        template_repository: SmartAccessRepository,
        device_repository: SmartAccessDeviceRepository,
    ) -> None:
        """初始化服务。

        Args:
            template_repository: 模板仓储。
            device_repository: SmartAccess 设备仓储。
        """
        self._templates = template_repository
        self._devices = device_repository

    def validate(self, device_id: str, graph: CanvasGraph) -> CanvasValidationResponse:
        """按设备已发布的锚点配置校验画布。

        Args:
            device_id: 设备 ID。
            graph: 画布。

        Returns:
            校验结果；设备不存在时视为一条问题。
        """
        device = self._devices.get_device(device_id)
        if device is None:
            return CanvasValidationResponse(
                ok=False,
                issues=[
                    CanvasIssue(message="SmartAccess 设备不存在，请先在站端发布设备")
                ],
            )
        return validate_graph(graph, device)

    def save(self, payload: CanvasSaveRequest, author: str) -> dict:
        """校验画布、转换成工作流并保存为云端模板版本。

        Args:
            payload: 保存请求。
            author: 创建人。

        Returns:
            入库后的模板记录。

        Raises:
            HTTPException: 标识不合法（400）、校验不通过（422）或版本已存在（409）。
        """
        if not TEMPLATE_ID_PATTERN.match(payload.template_id):
            raise HTTPException(
                status_code=400,
                detail="模板 ID 只能为中文、字母、数字、-、_，长度 2 到 64",
            )
        if not TEMPLATE_VERSION_PATTERN.match(payload.template_version):
            raise HTTPException(
                status_code=400,
                detail="模板版本只能为字母、数字、.、-、_，长度 1 到 32",
            )
        result = self.validate(payload.device_id, payload.graph)
        if not result.ok:
            raise HTTPException(
                status_code=422,
                detail=[issue.model_dump() for issue in result.issues],
            )
        device = self._devices.get_device(payload.device_id) or {}
        workflow = graph_to_workflow(
            payload.graph,
            template_id=payload.template_id,
            template_version=payload.template_version,
            author=author,
        )
        now = _now_text()
        record = {
            "template_id": payload.template_id,
            "template_version": payload.template_version,
            "workflow_id": payload.template_id,
            "name": payload.name.strip() or payload.template_id,
            "description": "",
            "anchor_profile": payload.device_id,
            "source_device_id": str(device.get("node_id") or ""),
            "source": "web",
            "status": "published",
            "step_count": len(workflow["steps"]),
            "workflow": workflow,
            "published_by": author,
            "created_by": author,
            "published_at": now,
            "updated_at": now,
            "layout": payload.graph.model_dump(mode="json"),
            "remark": payload.remark.strip(),
            "anchors_revision": str(device.get("anchors_revision") or ""),
        }
        try:
            return self._templates.insert_template(record)
        except SmartAccessTemplateVersionExists as exc:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "该模板版本已存在，云端模板的版本不可覆盖",
                    "next_version": next_version(payload.template_version),
                },
            ) from exc
```

- [x] **Step 8: 新增画布路由**

创建 `backend/app/api/routes/smartaccess_canvas.py`：

```python
"""SmartAccess 画布编排接口。"""

from fastapi import APIRouter, Depends

from app.api.routes.smartaccess import (
    _build_smartaccess_device_key,
    _get_permission_service,
    require_smartaccess_auth,
)
from app.runtime import get_smartaccess_canvas_service
from app.schemas.smartaccess import SmartAccessTemplateDetailResponse
from app.schemas.smartaccess_canvas import (
    CanvasSaveRequest,
    CanvasValidateRequest,
    CanvasValidationResponse,
)
from app.services.device_permission_service import DevicePermissionService

router = APIRouter(
    prefix="/api/smartaccess/canvas",
    tags=["smartaccess-canvas"],
    dependencies=[Depends(require_smartaccess_auth)],
)


@router.post("/validate", response_model=CanvasValidationResponse)
def validate_canvas(payload: CanvasValidateRequest) -> CanvasValidationResponse:
    """校验画布，不落库。"""
    return get_smartaccess_canvas_service().validate(payload.device_id, payload.graph)


@router.post("/save", response_model=SmartAccessTemplateDetailResponse)
def save_canvas(
    payload: CanvasSaveRequest,
    auth_context: dict = Depends(require_smartaccess_auth),
    permission_service: DevicePermissionService = Depends(_get_permission_service),
) -> SmartAccessTemplateDetailResponse:
    """校验并保存云端创建的模板版本。"""
    user = auth_context.get("user")
    if auth_context.get("auth_type") == "user":
        permission_service.assert_control(
            user,
            [_build_smartaccess_device_key(payload.device_id)],
        )
    author = str((user or {}).get("username") or "web")
    record = get_smartaccess_canvas_service().save(payload, author)
    return SmartAccessTemplateDetailResponse.model_validate(record)
```

- [x] **Step 9: 模板列表接口加来源过滤**

把 `backend/app/api/routes/smartaccess.py` 里的 `list_templates` 替换为：

```python
@router.get("/templates", response_model=SmartAccessTemplateListResponse)
def list_templates(
    keyword: str | None = Query(default=None),
    device_id: str | None = Query(default=None),
    source_device_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    source: str | None = Query(default=None),
) -> SmartAccessTemplateListResponse:
    """查询 SmartAccess 模板列表。"""
    records = get_smartaccess_service().list_templates(
        keyword,
        device_id,
        source_device_id,
        status,
        source,
    )
    return SmartAccessTemplateListResponse(
        items=[SmartAccessTemplateItem.model_validate(item) for item in records]
    )
```

- [x] **Step 10: 装配与挂载**

在 `backend/app/runtime.py` 做两处修改。`get_smartaccess_service` 改为：

```python
@lru_cache(maxsize=1)
def get_smartaccess_service() -> SmartAccessService:
    """构建并缓存 SmartAccess 服务。"""
    return SmartAccessService(
        repository=get_smartaccess_repository(),
        publisher=get_smartaccess_publisher(),
        data_repository=DataAssetRepository(),
        device_repository=SmartAccessDeviceRepository(get_database()),
    )
```

在它之后新增：

```python
@lru_cache(maxsize=1)
def get_smartaccess_canvas_service() -> SmartAccessCanvasService:
    """构建并缓存 SmartAccess 画布服务。"""
    return SmartAccessCanvasService(
        template_repository=get_smartaccess_repository(),
        device_repository=SmartAccessDeviceRepository(get_database()),
    )
```

导入区加一行（放在 `from app.services.smartaccess_service import SmartAccessService` 之前，保持字母序）：

```python
from app.services.smartaccess_canvas_service import SmartAccessCanvasService
```

在 `backend/app/api/app_factory.py` 的路由导入列表里，`smartaccess,` 之后加一行：

```python
    smartaccess_canvas,
```

`application.include_router(smartaccess.router)` 之后加一行：

```python
    application.include_router(smartaccess_canvas.router)
```

- [x] **Step 11: 运行全部后端测试，确认通过**

```bash
cd /e/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest -q
```

预期：全部 PASS。

- [x] **Step 12: 提交**

```bash
cd /e/github_project/SpecLabOS && git add backend/app backend/tests
git commit -m "画布编排：校验与保存接口、模板来源与待复核标记" -m "- 新增 POST /api/smartaccess/canvas/validate 与 /save，云端模板版本不可覆盖
- 模板列表与详情返回 source、remark、stale，列表支持按来源过滤
- 运行消息带 expires_at，运行记录带 template_source
- 服务与路由测试覆盖保存、版本冲突、待复核与不合法标识"
```

---

### Task 4: 前端接口封装与模板页改造

**Files:**
- Modify: `frontend/src/services/smartaccessApi.js`（`fetchSmartAccessTemplates`）
- Create: `frontend/src/services/smartaccessCanvasApi.js`
- Modify: `frontend/src/pages/SmartAccessTemplatesPage.jsx`

**Interfaces:**
- Consumes: 任务 1、任务 3 的接口
- Produces（任务 7 使用）:
  - `fetchSmartAccessDevices() -> Promise<Array<{device_id, node_id, name, anchors_revision, ...}>>`
  - `fetchSmartAccessDevice(deviceId) -> Promise<{device_id, node_id, anchors_revision, anchors, ...}>`
  - `validateSmartAccessCanvas(deviceId, graph) -> Promise<{ok, issues: [{node_id, field, message}], warnings}>`
  - `saveSmartAccessCanvasTemplate({template_id, template_version, device_id, name, remark, graph}) -> Promise<模板详情>`
  - 画板路由约定：`/smartaccess-canvas/new`；`/smartaccess-canvas/:templateId/:version/:mode`，`mode` 取 `edit` 或 `view`；查询参数 `source_device_id`，另存时加 `copy=1`

- [x] **Step 1: 模板列表接口支持按来源过滤**

把 `frontend/src/services/smartaccessApi.js` 里 `fetchSmartAccessTemplates` 的 `params` 替换为：

```js
    params: {
      keyword: filters.keyword || undefined,
      device_id: filters.device_id || undefined,
      status: filters.status && filters.status !== "all" ? filters.status : undefined,
      source: filters.source && filters.source !== "all" ? filters.source : undefined,
    },
```

- [x] **Step 2: 新增画布接口封装**

创建 `frontend/src/services/smartaccessCanvasApi.js`：

```js
import { http } from "./http";

/**
 * 获取 SmartAccess 接入的设备列表。
 *
 * Returns:
 *     设备列表，每项含 device_id、node_id、name、anchors_revision。
 */
export async function fetchSmartAccessDevices() {
  const response = await http.get("/api/smartaccess/devices");
  return response.data.items || [];
}

/**
 * 获取一台 SmartAccess 接入设备的详情，含锚点配置。
 *
 * Args:
 *     deviceId: 设备 ID。
 *
 * Returns:
 *     设备详情。
 */
export async function fetchSmartAccessDevice(deviceId) {
  const response = await http.get(
    `/api/smartaccess/devices/${encodeURIComponent(deviceId)}`
  );
  return response.data;
}

/**
 * 校验画布，不落库。
 *
 * Args:
 *     deviceId: 设备 ID。
 *     graph: 画布 JSON。
 *
 * Returns:
 *     校验结果，含 ok 与 issues（node_id、field、message）。
 */
export async function validateSmartAccessCanvas(deviceId, graph) {
  const response = await http.post("/api/smartaccess/canvas/validate", {
    device_id: deviceId,
    graph,
  });
  return response.data;
}

/**
 * 校验并保存画布为云端模板版本。
 *
 * Args:
 *     payload: template_id、template_version、device_id、name、remark、graph。
 *
 * Returns:
 *     模板详情。
 *
 * Throws:
 *     版本已存在时 axios 异常的 response.data.detail 为 {message, next_version}；
 *     标识不合法为 400；校验不通过为 422，detail 为 issues 数组。
 */
export async function saveSmartAccessCanvasTemplate(payload) {
  const response = await http.post("/api/smartaccess/canvas/save", payload);
  return response.data;
}
```

- [x] **Step 3: 改造模板页**

对 `frontend/src/pages/SmartAccessTemplatesPage.jsx` 做以下修改。

把文件顶部的导入（第 1 到 26 行）替换为：

```jsx
import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Button,
  Card,
  Descriptions,
  Drawer,
  Empty,
  Form,
  Input,
  Modal,
  Select,
  Space,
  Table,
  Tag,
  Typography,
  message,
} from "antd";
import {
  CopyOutlined,
  DeleteOutlined,
  EditOutlined,
  EyeOutlined,
  PlayCircleOutlined,
  PlusOutlined,
  ReloadOutlined,
} from "@ant-design/icons";

import PageToolbar from "../components/PageToolbar";
import StatusTag from "../components/StatusTag";
import {
  createSmartAccessRun,
  deleteSmartAccessTemplate,
  fetchSmartAccessTemplateDetail,
  fetchSmartAccessTemplates,
} from "../services/smartaccessApi";
```

在 `STATUS_OPTIONS` 之后追加：

```jsx
const SOURCE_OPTIONS = [
  { label: "全部来源", value: "all" },
  { label: "云端创建", value: "web" },
  { label: "站端发布", value: "smartaccess" },
];

const SOURCE_LABELS = { web: "云端创建", smartaccess: "站端发布" };
```

在 `SmartAccessTemplatesPage` 函数开头 `const [filterForm] = Form.useForm();` 之前加一行：

```jsx
  const navigate = useNavigate();
```

在 `columns` 里，紧接「工作流」那一列（`{ title: "工作流", dataIndex: "name", key: "name" },`）之后插入：

```jsx
    {
      title: "来源",
      dataIndex: "source",
      key: "source",
      render: (value, record) => (
        <Space size={4}>
          <Tag color={value === "web" ? "blue" : "default"}>
            {SOURCE_LABELS[value] || "站端发布"}
          </Tag>
          {record.stale ? <Tag color="orange">待复核</Tag> : null}
        </Space>
      ),
    },
```

把 `columns` 里的「操作」列（从 `title: "操作"` 到该列结束）替换为：

```jsx
    {
      title: "操作",
      key: "actions",
      render: (_, record) => {
        const isWeb = record.source === "web";
        const base = `/smartaccess-canvas/${encodeURIComponent(
          record.template_id
        )}/${encodeURIComponent(record.template_version)}`;
        const query = `?source_device_id=${encodeURIComponent(
          record.source_device_id || ""
        )}`;
        return (
          <Space size={0}>
            {isWeb ? (
              <Button
                type="link"
                size="small"
                icon={<EditOutlined />}
                onClick={(e) => {
                  e.stopPropagation();
                  navigate(`${base}/edit${query}`);
                }}
              >
                编辑
              </Button>
            ) : (
              <>
                <Button
                  type="link"
                  size="small"
                  icon={<EyeOutlined />}
                  onClick={(e) => {
                    e.stopPropagation();
                    navigate(`${base}/view${query}`);
                  }}
                >
                  查看
                </Button>
                <Button
                  type="link"
                  size="small"
                  icon={<CopyOutlined />}
                  onClick={(e) => {
                    e.stopPropagation();
                    navigate(`${base}/edit${query}&copy=1`);
                  }}
                >
                  另存
                </Button>
              </>
            )}
            <Button
              type="link"
              size="small"
              icon={<PlayCircleOutlined />}
              onClick={(e) => {
                e.stopPropagation();
                openDetail(record);
              }}
            >
              下发
            </Button>
            <Button
              type="link"
              danger
              size="small"
              icon={<DeleteOutlined />}
              onClick={(e) => {
                e.stopPropagation();
                handleDelete(record);
              }}
            >
              删除
            </Button>
          </Space>
        );
      },
    },
```

在 `loadTemplates` 之前新增一个跳转函数：

```jsx
  /**
   * 进入画板新建云端工作流。
   */
  function openCanvasForNew() {
    navigate("/smartaccess-canvas/new");
  }
```

把页面顶部那行说明文字替换为：

```jsx
          SmartAccess 工作流模板：云端创建的可进画布编辑，站端发布的可查看与下发。
```

把 `useEffect` 里两处字段初始化替换为：

```jsx
  useEffect(() => {
    filterForm.setFieldsValue({
      keyword: "",
      device_id: "",
      status: "all",
      source: "all",
    });
    loadTemplates({
      keyword: "",
      device_id: "",
      status: "all",
      source: "all",
    });
  }, []);
```

把 `<Card title="工作流模板" extra={...}>` 的整个 `extra` 属性（从 `extra={` 到对应的闭合 `}`）替换为下面这段——「新建」按钮在前，筛选表单在后并多一个来源下拉：

```jsx
        extra={
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <Button type="primary" icon={<PlusOutlined />} onClick={openCanvasForNew}>
              新建工作流
            </Button>
            <Form form={filterForm} layout="inline" onFinish={loadTemplates}>
              <Form.Item name="keyword" style={{ marginBottom: 0 }}>
                <Input allowClear placeholder="搜索模板 ID 或工作流" style={{ width: 220 }} />
              </Form.Item>
              <Form.Item name="device_id" style={{ marginBottom: 0 }}>
                <Input allowClear placeholder="目标设备" style={{ width: 180 }} />
              </Form.Item>
              <Form.Item name="status" style={{ marginBottom: 0 }}>
                <Select options={STATUS_OPTIONS} style={{ width: 140 }} />
              </Form.Item>
              <Form.Item name="source" style={{ marginBottom: 0 }}>
                <Select options={SOURCE_OPTIONS} style={{ width: 140 }} />
              </Form.Item>
              <Form.Item style={{ marginBottom: 0 }}>
                <Space>
                  <Button htmlType="submit" type="primary">
                    查询
                  </Button>
                  <Button
                    icon={<ReloadOutlined />}
                    onClick={() => {
                      filterForm.resetFields();
                      filterForm.setFieldsValue({
                        keyword: "",
                        device_id: "",
                        status: "all",
                        source: "all",
                      });
                      loadTemplates({
                        keyword: "",
                        device_id: "",
                        status: "all",
                        source: "all",
                      });
                    }}
                  >
                    重置
                  </Button>
                </Space>
              </Form.Item>
            </Form>
          </div>
        }
```

在抽屉的 `<Descriptions>` 里，「发布执行端」一项之后插入两项：

```jsx
            <Descriptions.Item label="来源">
              {SOURCE_LABELS[detail?.source] || "站端发布"}
              {detail?.stale ? (
                <Tag color="orange" style={{ marginLeft: 8 }}>
                  设备锚点已更新，请复核
                </Tag>
              ) : null}
            </Descriptions.Item>
            <Descriptions.Item label="备注">{detail?.remark || "--"}</Descriptions.Item>
```

- [x] **Step 4: 构建确认语法正确**

```bash
cd /e/github_project/SpecLabOS/frontend && npm run build
```

预期：构建成功，无报错。

- [ ] **Step 5: 手工检查模板页**（已按裁决并入 Task 8 的走查，未在本任务执行）

启动后端（`cd backend && conda run -n SpecLabOS python main.py`）与前端开发服务器（`cd frontend && npm run dev`），用 playwright-cli 打开 `http://127.0.0.1:5173`，登录后进入「工作流中心 → SmartAccess 模板」，确认：

- 列表多出「来源」列，筛选栏多出「全部来源」下拉，「新建工作流」按钮可见。
- 站端发布的模板行显示「站端发布」，操作里有查看、另存、下发、删除。
- 点「新建工作流」跳到 `/smartaccess-canvas/new`（此时页面还不存在，显示空白或 404 属预期，任务 7 补上）。

- [x] **Step 6: 提交**

```bash
cd /e/github_project/SpecLabOS && git add frontend/src/services/smartaccessApi.js frontend/src/services/smartaccessCanvasApi.js frontend/src/pages/SmartAccessTemplatesPage.jsx
git commit -m "SmartAccess 模板页支持来源区分与新建入口" -m "- 列表增加来源列、待复核标记与来源筛选
- 云端创建的模板可进画板编辑，站端发布的可查看、另存
- 新增画布接口封装"
```

---

### Task 5: 画布模型层（纯 JS）

**Files:**
- Create: `frontend/src/components/smartaccessCanvas/nodeLibrary.js`
- Create: `frontend/src/components/smartaccessCanvas/canvasModel.js`
- 验证脚本经标准输入交给 Node 运行，不落盘

**Interfaces:**
- Consumes: 无
- Produces（任务 6、7 使用）:
  - `nodeLibrary.js`：`CANVAS_FORMAT`、`ACTION_GROUPS`、`NODE_META`、`OCR_MATCH_MODES`、`DEFAULT_INCREMENT_RULE`、`isActionType(type)`、`createNodeData(type)`、`summarizeNode(type, data)`
  - `canvasModel.js`：`NODE_MIME`、`LAYOUT_GAP`、`nextNodeId()`、`buildInitialFlow()`、`chainOrder(nodes, edges) -> {order, error}`、`canConnect(nodes, edges, connection) -> {ok, reason}`、`applyConnection(edges, connection)`、`insertNodeAtEnd(nodes, edges, type, position) -> {nodes, edges}`、`removeNode(nodes, edges, nodeId) -> {nodes, edges}`、`applyDeletion(nodes, edges, deletion) -> {nodes, edges}`、`autoLayout(nodes, edges) -> nodes`、`applySeq(nodes, edges) -> nodes`、`serializeGraph(deviceId, nodes, edges)`、`graphToFlow(graph) -> {nodes, edges}`、`deviceViews(anchors) -> string[]`、`anchorsForView(anchors, viewId) -> object[]`、`localValidate(nodes, edges, anchors) -> issues[]`、`workflowToGraph(workflow) -> {nodes, edges, unsupported}`
  - 画布运行时的节点形状与持久化形状一致：`{id, type, position: {x, y}, data}`；起止节点带 `deletable: false`；`data.seq` 是执行序号（仅运行时）

- [x] **Step 1: 新建节点库定义**

创建 `frontend/src/components/smartaccessCanvas/nodeLibrary.js`：

```js
/** 画布 JSON 的格式标识。 */
export const CANVAS_FORMAT = "sa-canvas/v1";

/** 节点库分组，按动作组织。 */
export const ACTION_GROUPS = [
  { key: "mouse", label: "鼠标键盘", items: ["click", "double_click", "hotkey", "press_enter"] },
  { key: "input", label: "输入", items: ["type"] },
  { key: "vision", label: "识别", items: ["ocr"] },
  { key: "flow", label: "等待", items: ["wait"] },
];

/** 每种节点的展示信息。kind 为 terminal 的是起止节点，其余是动作节点。 */
export const NODE_META = {
  start: { label: "开始", kind: "terminal" },
  end: { label: "结束", kind: "terminal" },
  click: { label: "单击", kind: "action", hasAnchor: true },
  double_click: { label: "双击", kind: "action", hasAnchor: true },
  type: { label: "输入", kind: "action", hasAnchor: true },
  hotkey: { label: "快捷键", kind: "action", hasAnchor: true },
  press_enter: { label: "回车", kind: "action", hasAnchor: true },
  ocr: { label: "OCR 识别", kind: "action", hasAnchor: true },
  wait: { label: "等待", kind: "action", hasAnchor: false },
};

/** OCR 匹配方式选项。 */
export const OCR_MATCH_MODES = [
  { value: "contains", label: "包含" },
  { value: "equals", label: "完全相等" },
  { value: "regex", label: "正则" },
  { value: "not_empty", label: "非空" },
  { value: "none", label: "不判断" },
];

const OCR_MATCH_LABELS = Object.fromEntries(
  OCR_MATCH_MODES.map((item) => [item.value, item.label])
);

/** 递增规则的默认值，与站端工作流契约一致。 */
export const DEFAULT_INCREMENT_RULE = {
  pattern: "{device_id}-{author}-{date}-{counter:03d}",
  start: 1,
  width: 3,
  sequence_key: "default",
  date_format: "%Y%m%d",
  min_value: null,
  max_value: null,
  cycle: false,
};

/**
 * 判断节点类型是否为动作节点。
 *
 * Args:
 *     type: 节点类型。
 *
 * Returns:
 *     是动作节点时返回 true。
 */
export function isActionType(type) {
  return NODE_META[type]?.kind === "action";
}

/**
 * 生成某种动作节点的默认数据。
 *
 * Args:
 *     type: 节点类型。
 *
 * Returns:
 *     节点 data 的默认值。
 */
export function createNodeData(type) {
  if (!isActionType(type)) {
    return {};
  }
  const data = { waitSeconds: 1, requiresConfirmation: false };
  if (type === "wait") {
    return data;
  }
  data.viewId = "main";
  data.anchorId = undefined;
  if (type === "type") {
    data.value = "";
    data.inputMode = "free";
  }
  if (type === "hotkey") {
    data.value = "";
  }
  if (type === "ocr") {
    data.matchMode = "not_empty";
    data.expectedText = "";
    data.timeoutSeconds = 10;
    data.pollIntervalSeconds = 0.5;
  }
  return data;
}

/**
 * 生成节点折叠时显示的参数摘要。
 *
 * Args:
 *     type: 节点类型。
 *     data: 节点数据。
 *
 * Returns:
 *     一行摘要文本。
 */
export function summarizeNode(type, data = {}) {
  const parts = [];
  if (type !== "wait") {
    parts.push(
      [data.viewId && data.viewId !== "main" ? data.viewId : "", data.anchorId || "未选锚点"]
        .filter(Boolean)
        .join(" / ")
    );
  }
  if (type === "type") {
    parts.push(data.inputMode === "incrementing" ? "递增式" : data.value || "未填写");
  }
  if (type === "hotkey") {
    parts.push(data.value || "未填写");
  }
  if (type === "ocr") {
    parts.push(
      [OCR_MATCH_LABELS[data.matchMode] || "", data.expectedText || ""]
        .filter(Boolean)
        .join(" ")
    );
  }
  if (type === "wait") {
    parts.push(`${data.waitSeconds ?? 1} 秒`);
  }
  return parts.filter(Boolean).join(" · ") || "待配置";
}
```

- [x] **Step 2: 新建画布模型**

创建 `frontend/src/components/smartaccessCanvas/canvasModel.js`。注意它导入 `nodeLibrary` 时带 `.js` 扩展名：Step 3 要用 Node 原生 ESM 直接加载这个文件，Node 不解析无扩展名的相对导入；其余 JSX 文件由 Vite 打包，沿用仓库现有的无扩展名写法。

```js
import {
  CANVAS_FORMAT,
  NODE_META,
  createNodeData,
  isActionType,
} from "./nodeLibrary.js";

/** 从节点库拖拽时写入 dataTransfer 的类型标识。 */
export const NODE_MIME = "application/smartaccess-node";

/** 自动布局时相邻节点的水平间距（像素）。 */
export const LAYOUT_GAP = 340;

/** 工作流步骤里画布能够表达的字段；出现其他有值的字段时不允许另存为云端副本。 */
const EXPRESSIBLE_STEP_KEYS = new Set([
  "id",
  "anchor_id",
  "view_id",
  "action",
  "value",
  "input_mode",
  "increment_rule",
  "expected_text",
  "expected_candidates",
  "match_mode",
  "timeout_seconds",
  "poll_interval_seconds",
  "wait_seconds",
  "requires_confirmation",
]);

let nodeCounter = 0;

/**
 * 生成一个不会与已有节点冲突的新节点 ID。
 *
 * Returns:
 *     节点 ID。
 */
export function nextNodeId() {
  nodeCounter += 1;
  return `n_${Date.now().toString(36)}_${nodeCounter}`;
}

/**
 * 生成新画布的初始内容：开始与结束直接相连。
 *
 * Returns:
 *     含 nodes 与 edges 的对象。
 */
export function buildInitialFlow() {
  const nodes = [
    { id: "start", type: "start", position: { x: 0, y: 200 }, data: {}, deletable: false },
    { id: "end", type: "end", position: { x: LAYOUT_GAP, y: 200 }, data: {}, deletable: false },
  ];
  const edges = [{ id: "e-start-end", source: "start", target: "end" }];
  return { nodes, edges };
}

/**
 * 计算从开始到结束的单链上的动作节点顺序。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *
 * Returns:
 *     order 为按执行顺序排列的动作节点；不满足单链时 order 为空数组，error 含 nodeId 与 message。
 */
export function chainOrder(nodes, edges) {
  const fail = (nodeId, message) => ({ order: [], error: { nodeId, message } });
  const byId = new Map(nodes.map((node) => [node.id, node]));
  const starts = nodes.filter((node) => node.type === "start");
  const ends = nodes.filter((node) => node.type === "end");
  if (starts.length !== 1) {
    return fail("", "画布必须恰好有一个开始节点");
  }
  if (ends.length !== 1) {
    return fail("", "画布必须恰好有一个结束节点");
  }
  const outgoing = new Map();
  const incoming = new Map();
  edges.forEach((edge) => {
    if (!byId.has(edge.source) || !byId.has(edge.target)) {
      return;
    }
    if (!outgoing.has(edge.source)) {
      outgoing.set(edge.source, []);
    }
    outgoing.get(edge.source).push(edge.target);
    if (!incoming.has(edge.target)) {
      incoming.set(edge.target, []);
    }
    incoming.get(edge.target).push(edge.source);
  });
  const start = starts[0];
  const end = ends[0];
  if ((incoming.get(start.id) || []).length) {
    return fail(start.id, "不能连线进入开始节点");
  }
  if ((outgoing.get(end.id) || []).length) {
    return fail(end.id, "不能从结束节点连出");
  }
  if ((outgoing.get(start.id) || []).length !== 1) {
    return fail(start.id, "开始节点必须连出一条线");
  }
  if ((incoming.get(end.id) || []).length !== 1) {
    return fail(end.id, "结束节点必须连入一条线");
  }
  for (const node of nodes) {
    if (!isActionType(node.type)) {
      continue;
    }
    if ((incoming.get(node.id) || []).length !== 1) {
      return fail(node.id, "每个动作节点必须有且只有一条入线");
    }
    if ((outgoing.get(node.id) || []).length !== 1) {
      return fail(node.id, "每个动作节点必须有且只有一条出线");
    }
  }
  const order = [];
  const visited = new Set([start.id]);
  let current = start;
  while (current.type !== "end") {
    const nextId = outgoing.get(current.id)[0];
    if (visited.has(nextId)) {
      return fail(nextId, "画布中存在环");
    }
    visited.add(nextId);
    current = byId.get(nextId);
    if (current.type !== "end") {
      order.push(current);
    }
  }
  if (visited.size !== nodes.length) {
    const orphan = nodes.find((node) => !visited.has(node.id));
    return fail(orphan.id, "存在未连入主链的节点");
  }
  return { order, error: null };
}

/**
 * 判断一条连线是否允许（单链规则）。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *     connection: 待建立的连线，含 source 与 target。
 *
 * Returns:
 *     ok 为是否允许，reason 为被拒绝时的提示。
 */
export function canConnect(nodes, edges, connection) {
  const { source, target } = connection;
  const reject = (reason) => ({ ok: false, reason });
  if (!source || !target) {
    return reject("连线不完整");
  }
  if (source === target) {
    return reject("不能连到自己");
  }
  const byId = new Map(nodes.map((node) => [node.id, node]));
  const sourceNode = byId.get(source);
  const targetNode = byId.get(target);
  if (!sourceNode || !targetNode) {
    return reject("节点不存在");
  }
  if (sourceNode.type === "end") {
    return reject("结束节点不能连出");
  }
  if (targetNode.type === "start") {
    return reject("开始节点不能连入");
  }
  const live = edges.filter((edge) => edge.source && edge.target);
  if (live.some((edge) => edge.source === source && edge.target === target)) {
    return reject("这两个节点已经连过");
  }
  if (live.some((edge) => edge.target === target)) {
    return reject("目标节点已有一条入线，每个节点只能有一条入线");
  }
  if (live.some((edge) => edge.source === source)) {
    return reject("来源节点已有一条出线，每个节点只能有一条出线");
  }
  return { ok: true, reason: "" };
}

/**
 * 把一条合法连线加到连线列表开头。
 *
 * Args:
 *     edges: 画布连线列表。
 *     connection: 含 source 与 target 的连线。
 *
 * Returns:
 *     新的连线列表。
 */
export function applyConnection(edges, connection) {
  const { source, target } = connection;
  return [{ id: `e-${source}-${target}`, source, target }, ...edges];
}

/**
 * 在链路末尾（结束节点之前）插入一个新节点。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *     type: 动作类型。
 *     position: 新节点坐标。
 *
 * Returns:
 *     含 nodes 与 edges 的新对象；结束节点必要时右移，始终排在新节点右侧。
 */
export function insertNodeAtEnd(nodes, edges, type, position) {
  const { order } = chainOrder(nodes, edges);
  const lastId = order.length ? order[order.length - 1].id : "start";
  const node = { id: nextNodeId(), type, position, data: createNodeData(type) };
  const rest = edges.filter(
    (edge) => !(edge.source === lastId && edge.target === "end")
  );
  // 结束节点始终排在新节点右侧，避免两者重叠。
  const endX = Math.max(
    nodes.find((item) => item.type === "end")?.position?.x ?? 0,
    position.x + LAYOUT_GAP
  );
  return {
    nodes: [
      ...nodes.map((item) =>
        item.type === "end"
          ? { ...item, position: { ...item.position, x: endX } }
          : item
      ),
      node,
    ],
    edges: [
      ...rest,
      { id: `e-${lastId}-${node.id}`, source: lastId, target: node.id },
      { id: `e-${node.id}-end`, source: node.id, target: "end" },
    ],
  };
}

/**
 * 删除一个动作节点，并把它的前驱与后继连起来。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *     nodeId: 要删除的节点 ID。
 *
 * Returns:
 *     含 nodes 与 edges 的新对象；起止节点不会被删除。
 */
export function removeNode(nodes, edges, nodeId) {
  const target = nodes.find((node) => node.id === nodeId);
  if (!target || !isActionType(target.type)) {
    return { nodes, edges };
  }
  const incoming = edges.find((edge) => edge.target === nodeId);
  const outgoing = edges.find((edge) => edge.source === nodeId);
  const rest = edges.filter(
    (edge) => edge.source !== nodeId && edge.target !== nodeId
  );
  const bridge =
    incoming && outgoing
      ? [
          {
            id: `e-${incoming.source}-${outgoing.target}`,
            source: incoming.source,
            target: outgoing.target,
          },
        ]
      : [];
  return { nodes: nodes.filter((node) => node.id !== nodeId), edges: [...rest, ...bridge] };
}

/**
 * 应用一次删除操作：被单独选中的连线直接移除；被删除的节点连同与它相连的连线交给
 * removeNode，由它把前驱接到后继。
 *
 * React Flow 会把被删节点的连带连线一并放进 deletion.edges，不能先把它们滤掉，
 * 否则 removeNode 找不到入边与出边，链路会被斩断。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *     deletion: React Flow 的 onBeforeDelete 入参，含 nodes 与 edges。
 *
 * Returns:
 *     含 nodes 与 edges 的新对象。
 */
export function applyDeletion(nodes, edges, deletion) {
  const deletedIds = new Set((deletion?.nodes || []).map((node) => node.id));
  let nextNodes = nodes;
  let nextEdges = edges.filter(
    (edge) =>
      !(deletion?.edges || []).some((deleted) => deleted.id === edge.id) ||
      deletedIds.has(edge.source) ||
      deletedIds.has(edge.target)
  );
  (deletion?.nodes || []).forEach((node) => {
    const next = removeNode(nextNodes, nextEdges, node.id);
    nextNodes = next.nodes;
    nextEdges = next.edges;
  });
  return { nodes: nextNodes, edges: nextEdges };
}

/**
 * 按链路顺序从左到右重新排布节点；不在链上的节点保持原位。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *
 * Returns:
 *     重新排布后的节点列表。
 */
export function autoLayout(nodes, edges) {
  const { order } = chainOrder(nodes, edges);
  const xOf = new Map([["start", 0]]);
  order.forEach((node, index) => xOf.set(node.id, (index + 1) * LAYOUT_GAP));
  xOf.set("end", (order.length + 1) * LAYOUT_GAP);
  return nodes.map((node) =>
    xOf.has(node.id) ? { ...node, position: { x: xOf.get(node.id), y: 200 } } : node
  );
}

/**
 * 给链上的动作节点写入执行序号（data.seq），不在链上的清空。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *
 * Returns:
 *     新的节点列表；没有任何变化时返回原数组。
 */
export function applySeq(nodes, edges) {
  const { order, error } = chainOrder(nodes, edges);
  const seqOf = new Map();
  if (!error) {
    order.forEach((node, index) => seqOf.set(node.id, index + 1));
  }
  let changed = false;
  const next = nodes.map((node) => {
    if (!isActionType(node.type)) {
      return node;
    }
    const seq = seqOf.get(node.id) || null;
    if ((node.data?.seq ?? null) === seq) {
      return node;
    }
    changed = true;
    return { ...node, data: { ...(node.data || {}), seq } };
  });
  return changed ? next : nodes;
}

/**
 * 把运行时的画布状态序列化成可保存的画布 JSON。
 *
 * Args:
 *     deviceId: 设备 ID。
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *
 * Returns:
 *     符合 sa-canvas/v1 的画布 JSON。
 */
export function serializeGraph(deviceId, nodes, edges) {
  const cleanData = (data = {}) => {
    const cleaned = {};
    Object.entries(data).forEach(([key, value]) => {
      if (key === "seq" || value === undefined) {
        return;
      }
      cleaned[key] = value;
    });
    return cleaned;
  };
  return {
    format: CANVAS_FORMAT,
    device_id: deviceId,
    nodes: nodes.map((node) => ({
      id: node.id,
      type: node.type,
      position: {
        x: Math.round(node.position?.x || 0),
        y: Math.round(node.position?.y || 0),
      },
      ...(isActionType(node.type) ? { data: cleanData(node.data) } : {}),
    })),
    edges: edges.map((edge, index) => ({
      id: edge.id || `e${index}`,
      source: edge.source,
      target: edge.target,
    })),
  };
}

/**
 * 把保存的画布 JSON 还原成运行时状态，并补齐节点默认值。
 *
 * Args:
 *     graph: 画布 JSON。
 *
 * Returns:
 *     含 nodes 与 edges 的对象。
 */
export function graphToFlow(graph) {
  const nodes = (graph?.nodes || []).map((node) => {
    const terminal = !isActionType(node.type);
    return {
      id: node.id,
      type: node.type,
      position: { x: node.position?.x || 0, y: node.position?.y || 0 },
      data: terminal ? {} : { ...createNodeData(node.type), ...(node.data || {}) },
      deletable: terminal ? false : undefined,
    };
  });
  const edges = (graph?.edges || []).map((edge, index) => ({
    id: edge.id || `e${index}`,
    source: edge.source,
    target: edge.target,
  }));
  return { nodes, edges };
}

/**
 * 返回设备的视图 ID 列表。
 *
 * Args:
 *     anchors: 设备锚点配置。
 *
 * Returns:
 *     视图 ID 列表；锚点全在顶层时返回 ["main"]。
 */
export function deviceViews(anchors) {
  const views = Array.isArray(anchors?.views) ? anchors.views : [];
  const ids = views.map((view) => String(view?.view_id || "")).filter(Boolean);
  if (ids.length) {
    return ids;
  }
  return Array.isArray(anchors?.anchors) && anchors.anchors.length ? ["main"] : [];
}

/**
 * 返回某个视图下的锚点列表。
 *
 * Args:
 *     anchors: 设备锚点配置。
 *     viewId: 视图 ID。
 *
 * Returns:
 *     锚点对象列表。
 */
export function anchorsForView(anchors, viewId) {
  const onlyObjects = (list) =>
    (Array.isArray(list) ? list : []).filter(
      (item) => item && typeof item === "object"
    );
  const views = Array.isArray(anchors?.views) ? anchors.views : [];
  const view = views.find((item) => String(item?.view_id || "") === String(viewId));
  if (view) {
    return onlyObjects(view.anchors);
  }
  if (!views.length && String(viewId) === "main") {
    return onlyObjects(anchors?.anchors);
  }
  return [];
}

/**
 * 在浏览器里做即时校验（必填项、锚点存在、链路完整）。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *     anchors: 设备锚点配置；为空时跳过锚点存在性检查。
 *
 * Returns:
 *     问题列表，每项含 node_id、field、message。
 */
export function localValidate(nodes, edges, anchors) {
  const issues = [];
  const { order, error } = chainOrder(nodes, edges);
  if (error) {
    issues.push({ node_id: error.nodeId, field: "", message: error.message });
    return issues;
  }
  if (!order.length) {
    issues.push({
      node_id: "",
      field: "",
      message: "画布上还没有动作节点，至少需要添加一个动作",
    });
    return issues;
  }
  order.forEach((node) => {
    const data = node.data || {};
    if (node.type === "wait") {
      if (!(Number(data.waitSeconds) > 0)) {
        issues.push({ node_id: node.id, field: "waitSeconds", message: "等待时长必须大于 0" });
      }
      return;
    }
    const viewId = data.viewId || "main";
    if (!data.anchorId) {
      issues.push({ node_id: node.id, field: "anchorId", message: "请选择锚点" });
    } else if (
      anchors &&
      !anchorsForView(anchors, viewId).some(
        (item) => String(item.id) === String(data.anchorId)
      )
    ) {
      issues.push({
        node_id: node.id,
        field: "anchorId",
        message: `锚点「${data.anchorId}」不在视图「${viewId}」中`,
      });
    }
    const needsValue =
      node.type === "hotkey" ||
      (node.type === "type" && data.inputMode !== "incrementing");
    if (needsValue && !String(data.value || "").trim()) {
      issues.push({
        node_id: node.id,
        field: "value",
        message: node.type === "type" ? "请填写输入值" : "请填写快捷键",
      });
    }
    if (
      node.type === "ocr" &&
      ["contains", "equals", "regex"].includes(data.matchMode) &&
      !String(data.expectedText || "").trim()
    ) {
      issues.push({
        node_id: node.id,
        field: "expectedText",
        message: "该匹配方式下期望文本必填",
      });
    }
  });
  return issues;
}

/**
 * 把工作流（站端模板或云端模板）铺成一行画布，用于只读展示或另存。
 *
 * Args:
 *     workflow: 工作流字典。
 *
 * Returns:
 *     nodes、edges，以及 unsupported（工作流是否含画布表达不了的内容）。
 */
export function workflowToGraph(workflow) {
  const steps = Array.isArray(workflow?.steps) ? workflow.steps : [];
  const nodes = [{ id: "start", type: "start", position: { x: 0, y: 200 }, data: {} }];
  const edges = [];
  let unsupported = false;
  let previousId = "start";
  steps.forEach((step, index) => {
    if (!isActionType(step?.action) || hasUnsupportedFields(step)) {
      unsupported = true;
      return;
    }
    const id = `n${index + 1}`;
    nodes.push({
      id,
      type: step.action,
      position: { x: (index + 1) * LAYOUT_GAP, y: 200 },
      data: stepToNodeData(step),
    });
    edges.push({ id: `e-${previousId}-${id}`, source: previousId, target: id });
    previousId = id;
  });
  nodes.push({
    id: "end",
    type: "end",
    position: { x: (steps.length + 1) * LAYOUT_GAP, y: 200 },
    data: {},
  });
  edges.push({ id: `e-${previousId}-end`, source: previousId, target: "end" });
  return { nodes, edges, unsupported };
}

/**
 * 判断工作流步骤是否含画布表达不了的字段。
 *
 * Args:
 *     step: 工作流步骤。
 *
 * Returns:
 *     含无法表达的内容时返回 true。
 */
function hasUnsupportedFields(step) {
  if (Array.isArray(step?.expected_text)) {
    return true;
  }
  return Object.keys(step || {}).some((key) => {
    if (EXPRESSIBLE_STEP_KEYS.has(key)) {
      return false;
    }
    const value = step[key];
    const empty =
      value === null ||
      value === undefined ||
      value === "" ||
      (Array.isArray(value) && value.length === 0);
    return !empty;
  });
}

/**
 * 把工作流步骤转换成节点数据（工作流契约字段到画布字段的逆映射）。
 *
 * Args:
 *     step: 工作流步骤。
 *
 * Returns:
 *     节点 data。
 */
function stepToNodeData(step) {
  const data = {
    waitSeconds: step.wait_seconds ?? 1,
    requiresConfirmation: Boolean(step.requires_confirmation),
  };
  if (step.action === "wait") {
    return data;
  }
  data.viewId = step.view_id || "main";
  data.anchorId = step.anchor_id || undefined;
  if (step.action === "type") {
    data.value = step.value ?? "";
    data.inputMode = step.input_mode || "free";
    if (step.increment_rule) {
      data.incrementRule = { ...step.increment_rule };
    }
  }
  if (step.action === "hotkey") {
    data.value = step.value ?? "";
  }
  if (step.action === "ocr") {
    data.matchMode = step.match_mode || "not_empty";
    data.expectedText = step.expected_text ?? "";
    if (Array.isArray(step.expected_candidates) && step.expected_candidates.length) {
      data.expectedCandidates = step.expected_candidates;
    }
    data.timeoutSeconds = step.timeout_seconds ?? 10;
    data.pollIntervalSeconds = step.poll_interval_seconds ?? 0.5;
  }
  return data;
}
```

- [x] **Step 3: 用 Node 运行验证脚本（经标准输入，不落盘）**

本机 Node 24 默认支持对 `.js` 的 ESM 语法探测，标准输入模块里的相对导入按当前目录解析，所以脚本不需要写成文件。在 `frontend/` 目录下执行：

```bash
cd /e/github_project/SpecLabOS/frontend && node --input-type=module - <<'EOF'
import assert from "node:assert/strict";
import {
  anchorsForView,
  applyDeletion,
  applySeq,
  autoLayout,
  buildInitialFlow,
  canConnect,
  chainOrder,
  deviceViews,
  insertNodeAtEnd,
  localValidate,
  removeNode,
  serializeGraph,
  workflowToGraph,
} from "./src/components/smartaccessCanvas/canvasModel.js";

const anchors = {
  views: [{ view_id: "main", anchors: [{ id: "开始按钮" }] }],
};
assert.deepEqual(deviceViews(anchors), ["main"]);
assert.deepEqual(deviceViews({ anchors: [{ id: "按钮" }] }), ["main"]);
assert.equal(anchorsForView({ anchors: [{ id: "按钮" }] }, "main").length, 1);

let flow = buildInitialFlow();
assert.deepEqual(chainOrder(flow.nodes, flow.edges).order, []);
flow = insertNodeAtEnd(flow.nodes, flow.edges, "click", { x: 340, y: 200 });
flow = insertNodeAtEnd(flow.nodes, flow.edges, "type", { x: 680, y: 200 });
const order = chainOrder(flow.nodes, flow.edges).order;
assert.deepEqual(order.map((node) => node.type), ["click", "type"]);
assert.deepEqual(
  localValidate(flow.nodes, flow.edges, anchors).map((issue) => issue.field),
  ["anchorId", "anchorId", "value"]
);
flow = {
  ...flow,
  nodes: flow.nodes.map((node) =>
    node.type === "click"
      ? { ...node, data: { ...node.data, anchorId: "开始按钮" } }
      : node.type === "type"
        ? { ...node, data: { ...node.data, anchorId: "开始按钮", value: "a" } }
        : node
  ),
};
assert.deepEqual(localValidate(flow.nodes, flow.edges, anchors), []);
assert.deepEqual(applySeq(flow.nodes, flow.edges).filter((n) => n.data?.seq).map((n) => n.data.seq), [1, 2]);
assert.equal(canConnect(flow.nodes, flow.edges, { source: "start", target: "end" }).ok, false);
assert.equal(canConnect(flow.nodes, flow.edges, { source: "end", target: "start" }).ok, false);
flow = removeNode(flow.nodes, flow.edges, order[0].id);
assert.equal(flow.nodes.length, 3);
assert.deepEqual(chainOrder(flow.nodes, flow.edges).order.map((node) => node.type), ["type"]);
flow = { nodes: autoLayout(flow.nodes, flow.edges), edges: flow.edges };
assert.deepEqual(
  flow.nodes.map((node) => node.position.x).sort((a, b) => a - b),
  [0, 340, 680]
);
const graph = serializeGraph("dev-1", flow.nodes, flow.edges);
assert.equal(graph.format, "sa-canvas/v1");
assert.equal(graph.nodes[0].data, undefined);
assert.equal(
  graph.nodes.find((node) => node.type === "type").data.seq,
  undefined
);

const view = workflowToGraph({
  steps: [
    { id: "step_1", action: "click", anchor_id: "开始按钮", view_id: "main", requires_confirmation: false, wait_seconds: 1 },
    { id: "step_2", action: "ocr", anchor_id: "状态", match_mode: "contains", expected_text: "OK", timeout_seconds: 10, poll_interval_seconds: 0.5 },
  ],
});
assert.equal(view.unsupported, false);
assert.deepEqual(chainOrder(view.nodes, view.edges).order.map((node) => node.type), ["click", "ocr"]);
const legacy = workflowToGraph({
  steps: [{ id: "step_1", action: "click", anchor_id: "a", min_confidence: 0.7 }],
});
assert.equal(legacy.unsupported, true);

// 键盘删除：React Flow 会把被删节点的连带连线一并传进来，链路必须被接回而不是斩断。
flow = insertNodeAtEnd(flow.nodes, flow.edges, "wait", { x: 1020, y: 200 });
assert.deepEqual(
  chainOrder(flow.nodes, flow.edges).order.map((node) => node.type),
  ["type", "wait"]
);
const waitNode = chainOrder(flow.nodes, flow.edges).order[1];
assert.ok(
  flow.nodes.find((node) => node.type === "end").position.x > waitNode.position.x
);
const linkedEdges = flow.edges.filter(
  (edge) => edge.source === waitNode.id || edge.target === waitNode.id
);
const afterKeyboardDelete = applyDeletion(flow.nodes, flow.edges, {
  nodes: [{ id: waitNode.id }],
  edges: linkedEdges,
});
assert.deepEqual(
  chainOrder(afterKeyboardDelete.nodes, afterKeyboardDelete.edges).order.map(
    (node) => node.type
  ),
  ["type"]
);
const loneEdge = afterKeyboardDelete.edges[0];
const afterEdgeDelete = applyDeletion(
  afterKeyboardDelete.nodes,
  afterKeyboardDelete.edges,
  { nodes: [], edges: [loneEdge] }
);
assert.equal(afterEdgeDelete.edges.length, afterKeyboardDelete.edges.length - 1);
assert.equal(afterEdgeDelete.nodes, afterKeyboardDelete.nodes);
console.log("canvasModel 校验通过");
EOF
```

预期：最后一行输出 `canvasModel 校验通过`。Node 会对没有声明模块类型的 `.js` 打印一条 `MODULE_TYPELESS_PACKAGE_JSON` 警告，属正常，不要为了消除它去改 `package.json`。

- [x] **Step 4: 提交**

```bash
cd /e/github_project/SpecLabOS && git add frontend/src/components/smartaccessCanvas/nodeLibrary.js frontend/src/components/smartaccessCanvas/canvasModel.js
git commit -m "画布模型层：节点库定义与单链图模型" -m "- 节点库按动作分组，含默认参数与摘要
- 单链判定、连线规则、增删节点、自动布局、序列化与还原
- 工作流与画布的互转，含画布无法表达内容的检测
- 浏览器即时校验"
```

---

### Task 6: 画布组件

**Files:**
- Create: `frontend/src/components/smartaccessCanvas/canvasContext.js`
- Create: `frontend/src/components/smartaccessCanvas/IncrementRuleDialog.jsx`
- Create: `frontend/src/components/smartaccessCanvas/StepNodeForm.jsx`
- Create: `frontend/src/components/smartaccessCanvas/StepNode.jsx`
- Create: `frontend/src/components/smartaccessCanvas/NodePalette.jsx`
- Create: `frontend/src/components/smartaccessCanvas/CanvasEditor.jsx`
- Create: `frontend/src/styles/smartaccess-canvas.css`
- Modify: `frontend/package.json`、`frontend/package-lock.json`（`npm install` 产生）

**Interfaces:**
- Consumes: 任务 5 的 `canvasModel.js`、`nodeLibrary.js`
- Produces（任务 7 使用）:
  - `CanvasEditor`（默认导出），props：`deviceId`、`initialGraph`（为空时新建）、`readOnly`、`anchors`、`issues`、`onChange(graph)`；`ref` 暴露 `{ addNode(type), autoLayout(), fitView(options), focusNode(nodeId) }`
  - `NodePalette`，props：`onAdd(type)`、`onDragStart(event, type)`

- [x] **Step 1: 安装 React Flow**

```bash
cd /e/github_project/SpecLabOS/frontend && npm install @xyflow/react
```

预期：`package.json` 的 `dependencies` 里出现 `"@xyflow/react"`，版本为安装时解析到的当前主版本（2026-12 为 13.x）。本任务用到的组件、hooks 与 props 在 12 与 13 中同名同形；若安装到的是更新的主版本，先核对这些名称在它的类型定义里仍然存在再继续。

- [x] **Step 2: 新建画布操作上下文**

创建 `frontend/src/components/smartaccessCanvas/canvasContext.js`：

```js
import { createContext, useContext } from "react";

/** 画布内节点可用的操作与只读信息。 */
export const CanvasActionsContext = createContext(null);

/**
 * 读取画布操作上下文。
 *
 * Returns:
 *     { updateNodeData, removeNode, issues, readOnly, anchors }；在画布外使用时为 null。
 */
export function useCanvasActions() {
  return useContext(CanvasActionsContext);
}
```

- [x] **Step 3: 新建递增规则弹窗**

创建 `frontend/src/components/smartaccessCanvas/IncrementRuleDialog.jsx`：

```jsx
import React, { useEffect } from "react";
import { Form, Input, InputNumber, Modal, Switch } from "antd";
import { DEFAULT_INCREMENT_RULE } from "./nodeLibrary";

/**
 * 递增规则配置弹窗，字段与站端工作流页一致。
 *
 * Args:
 *     props.open: 是否显示。
 *     props.initialValue: 规则初始值。
 *     props.onCancel: 取消回调。
 *     props.onOk: 确认回调，参数为规则对象。
 *
 * Returns:
 *     弹窗元素。
 */
export default function IncrementRuleDialog({ open, initialValue, onCancel, onOk }) {
  const [form] = Form.useForm();

  useEffect(() => {
    if (open) {
      form.setFieldsValue({ ...DEFAULT_INCREMENT_RULE, ...(initialValue || {}) });
    }
  }, [open, initialValue, form]);

  /**
   * 校验并提交规则。
   */
  async function handleOk() {
    const values = await form.validateFields();
    onOk(values);
  }

  return (
    <Modal
      title="递增规则"
      open={open}
      onOk={handleOk}
      onCancel={onCancel}
      destroyOnClose
      width={520}
    >
      <Form form={form} layout="vertical" style={{ marginTop: 16 }}>
        <Form.Item
          name="sequence_key"
          label="变量名"
          rules={[{ required: true, message: "请输入变量名" }]}
        >
          <Input placeholder="例如 sample_no" />
        </Form.Item>
        <Form.Item
          name="pattern"
          label="模板"
          extra="可用占位符：{device_id}、{author}、{date}、{counter:03d}"
          rules={[{ required: true, message: "请输入模板" }]}
        >
          <Input placeholder="{device_id}-{author}-{date}-{counter:03d}" />
        </Form.Item>
        <Form.Item
          name="date_format"
          label="日期格式"
          rules={[{ required: true, message: "请输入日期格式" }]}
        >
          <Input placeholder="%Y%m%d" />
        </Form.Item>
        <Form.Item
          name="start"
          label="起始值"
          rules={[{ required: true, message: "请输入起始值" }]}
        >
          <InputNumber min={0} precision={0} style={{ width: "100%" }} />
        </Form.Item>
        <Form.Item
          name="width"
          label="计数位数"
          rules={[{ required: true, message: "请输入计数位数" }]}
        >
          <InputNumber min={1} max={10} precision={0} style={{ width: "100%" }} />
        </Form.Item>
        <Form.Item name="min_value" label="最小值">
          <InputNumber style={{ width: "100%" }} />
        </Form.Item>
        <Form.Item name="max_value" label="最大值" extra="开启循环时必填">
          <InputNumber style={{ width: "100%" }} />
        </Form.Item>
        <Form.Item name="cycle" label="循环" valuePropName="checked">
          <Switch />
        </Form.Item>
      </Form>
    </Modal>
  );
}
```

- [x] **Step 4: 新建节点表单**

创建 `frontend/src/components/smartaccessCanvas/StepNodeForm.jsx`：

```jsx
import React, { useState } from "react";
import { Button, Input, InputNumber, Radio, Select, Switch } from "antd";
import IncrementRuleDialog from "./IncrementRuleDialog";
import { OCR_MATCH_MODES } from "./nodeLibrary";
import { anchorsForView, deviceViews } from "./canvasModel";
import { useCanvasActions } from "./canvasContext";

const EXPECTED_TEXT_MODES = ["contains", "equals", "regex"];
const NUMBER_STYLE = { width: "100%" };

/**
 * 动作节点的配置表单：按动作显示适用字段。
 *
 * Args:
 *     props.type: 动作类型。
 *     props.data: 节点数据。
 *     props.onChange: 字段变化回调，参数为增量补丁。
 *     props.disabled: 只读时为 true。
 *
 * Returns:
 *     表单元素。
 */
export default function StepNodeForm({ type, data, onChange, disabled = false }) {
  const [ruleOpen, setRuleOpen] = useState(false);
  const { anchors } = useCanvasActions();
  const safe = data || {};
  const viewId = safe.viewId || "main";
  const views = deviceViews(anchors);
  const anchorOptions = anchorsForView(anchors, viewId).map((item) => ({
    value: String(item.id),
    label: String(item.id),
  }));
  const isWait = type === "wait";
  const isIncrementing = type === "type" && safe.inputMode === "incrementing";

  /**
   * 更新一个字段。
   *
   * Args:
   *     field: 画布字段名。
   *     value: 新值。
   */
  function set(field, value) {
    onChange({ [field]: value });
  }

  return (
    <div className="sa-canvas-form">
      {!isWait && (
        <>
          <Field label="视图">
            <Select
              size="small"
              disabled={disabled}
              value={viewId}
              options={views.map((item) => ({ value: item, label: item }))}
              onChange={(value) => set("viewId", value)}
              style={NUMBER_STYLE}
            />
          </Field>
          <Field label="锚点">
            <Select
              size="small"
              disabled={disabled}
              showSearch
              optionFilterProp="label"
              value={safe.anchorId}
              options={anchorOptions}
              placeholder="选择锚点"
              onChange={(value) => set("anchorId", value)}
              style={NUMBER_STYLE}
              notFoundContent={<span style={{ fontSize: 12 }}>该视图没有锚点</span>}
            />
          </Field>
        </>
      )}
      {type === "type" && (
        <>
          <Field label="输入模式">
            <Radio.Group
              size="small"
              disabled={disabled}
              value={safe.inputMode || "free"}
              options={[
                { label: "自由输入", value: "free" },
                { label: "递增式", value: "incrementing" },
              ]}
              onChange={(event) => set("inputMode", event.target.value)}
            />
          </Field>
          {isIncrementing && (
            <Field label="递增规则">
              <Button size="small" disabled={disabled} onClick={() => setRuleOpen(true)}>
                配置…
              </Button>
            </Field>
          )}
          <Field label={isIncrementing ? "输入值模板（可选）" : "输入值"}>
            <Input
              size="small"
              disabled={disabled}
              value={safe.value ?? ""}
              placeholder="可用 {input}、{date} 占位"
              onChange={(event) => set("value", event.target.value)}
            />
          </Field>
        </>
      )}
      {type === "hotkey" && (
        <Field label="快捷键">
          <Input
            size="small"
            disabled={disabled}
            value={safe.value ?? ""}
            placeholder="例如 ctrl+v"
            onChange={(event) => set("value", event.target.value)}
          />
        </Field>
      )}
      {type === "ocr" && (
        <>
          <Field label="匹配方式">
            <Select
              size="small"
              disabled={disabled}
              value={safe.matchMode || "not_empty"}
              options={OCR_MATCH_MODES}
              onChange={(value) => set("matchMode", value)}
              style={NUMBER_STYLE}
            />
          </Field>
          <Field label="期望文本">
            <Input
              size="small"
              disabled={disabled}
              value={safe.expectedText ?? ""}
              placeholder={EXPECTED_TEXT_MODES.includes(safe.matchMode) ? "必填" : "选填"}
              onChange={(event) => set("expectedText", event.target.value)}
            />
          </Field>
          <Field label="超时（秒）">
            <InputNumber
              size="small"
              disabled={disabled}
              min={0}
              max={3600}
              value={safe.timeoutSeconds ?? 10}
              onChange={(value) => set("timeoutSeconds", value)}
              style={NUMBER_STYLE}
            />
          </Field>
          <Field label="轮询间隔（秒）">
            <InputNumber
              size="small"
              disabled={disabled}
              min={0.1}
              max={60}
              step={0.1}
              value={safe.pollIntervalSeconds ?? 0.5}
              onChange={(value) => set("pollIntervalSeconds", value)}
              style={NUMBER_STYLE}
            />
          </Field>
        </>
      )}
      {isWait ? (
        <Field label="等待时长（秒）">
          <InputNumber
            size="small"
            disabled={disabled}
            min={0.1}
            max={3600}
            value={safe.waitSeconds ?? 1}
            onChange={(value) => set("waitSeconds", value)}
            style={NUMBER_STYLE}
          />
        </Field>
      ) : (
        <>
          <Field label="动作后等待（秒）">
            <InputNumber
              size="small"
              disabled={disabled}
              min={0}
              max={3600}
              value={safe.waitSeconds ?? 1}
              onChange={(value) => set("waitSeconds", value)}
              style={NUMBER_STYLE}
            />
          </Field>
          <Field label="执行前确认">
            <Switch
              size="small"
              disabled={disabled}
              checked={Boolean(safe.requiresConfirmation)}
              onChange={(value) => set("requiresConfirmation", value)}
            />
          </Field>
        </>
      )}
      <IncrementRuleDialog
        open={ruleOpen}
        initialValue={safe.incrementRule}
        onCancel={() => setRuleOpen(false)}
        onOk={(rule) => {
          set("incrementRule", rule);
          setRuleOpen(false);
        }}
      />
    </div>
  );
}

/**
 * 表单的一行：左侧字段名，右侧控件。
 *
 * Args:
 *     props.label: 字段名。
 *     props.children: 控件。
 *
 * Returns:
 *     一行表单。
 */
function Field({ label, children }) {
  return (
    <div className="sa-canvas-field">
      <span className="sa-canvas-field__label">{label}</span>
      <span className="sa-canvas-field__control">{children}</span>
    </div>
  );
}
```

- [x] **Step 5: 新建节点卡片**

创建 `frontend/src/components/smartaccessCanvas/StepNode.jsx`：

```jsx
import React from "react";
import { Handle, Position } from "@xyflow/react";
import { CloseOutlined } from "@ant-design/icons";
import StepNodeForm from "./StepNodeForm";
import { NODE_META, summarizeNode } from "./nodeLibrary";
import { useCanvasActions } from "./canvasContext";

/**
 * 画布节点卡片：起止节点显示为胶囊；动作节点未选中显示摘要，选中展开表单。
 *
 * React Flow 会传入 id、type、data、selected。
 *
 * Returns:
 *     节点卡片元素。
 */
export default function StepNode({ id, type, data, selected }) {
  const actions = useCanvasActions() || {};
  const meta = NODE_META[type] || { label: type, kind: "action" };
  const readOnly = Boolean(actions.readOnly);

  if (meta.kind === "terminal") {
    return (
      <div className="sa-canvas-terminal">
        {type === "end" && <Handle type="target" position={Position.Left} />}
        <span>{meta.label}</span>
        {type === "start" && <Handle type="source" position={Position.Right} />}
      </div>
    );
  }

  const nodeIssues = (actions.issues || []).filter((issue) => issue.node_id === id);
  const className = [
    "sa-canvas-node",
    selected ? "is-selected" : "",
    nodeIssues.length ? "has-error" : "",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <div className={className}>
      <Handle type="target" position={Position.Left} className="sa-canvas-handle" />
      <div className="sa-canvas-node__header">
        <span className="sa-canvas-node__badge">{meta.label}</span>
        <span className="sa-canvas-node__summary">{summarizeNode(type, data)}</span>
        {data.seq ? <span className="sa-canvas-node__seq">{data.seq}</span> : null}
        {!readOnly && (
          <button
            type="button"
            className="nodrag sa-canvas-node__close"
            aria-label="删除节点"
            onClick={(event) => {
              event.stopPropagation();
              actions.removeNode(id);
            }}
          >
            <CloseOutlined />
          </button>
        )}
      </div>
      {nodeIssues.map((issue) => (
        <div key={`${issue.node_id}-${issue.field}`} className="sa-canvas-node__issue">
          {issue.message}
        </div>
      ))}
      {selected && (
        <div className="nodrag nowheel sa-canvas-node__form">
          <StepNodeForm
            type={type}
            data={data}
            disabled={readOnly}
            onChange={(patch) => actions.updateNodeData(id, patch)}
          />
        </div>
      )}
      <Handle type="source" position={Position.Right} className="sa-canvas-handle" />
    </div>
  );
}
```

- [x] **Step 6: 新建节点库面板**

创建 `frontend/src/components/smartaccessCanvas/NodePalette.jsx`：

```jsx
import React from "react";
import { ACTION_GROUPS, NODE_META } from "./nodeLibrary";

/**
 * 画布左侧的节点库，按动作分组；点击或拖入画布添加。
 *
 * Args:
 *     props.onAdd: 点击添加的回调，参数为动作类型。
 *     props.onDragStart: 开始拖拽的回调，参数为事件与动作类型。
 *
 * Returns:
 *     节点库面板。
 */
export default function NodePalette({ onAdd, onDragStart }) {
  return (
    <aside className="sa-canvas-palette">
      <div className="sa-canvas-palette__title">节点库</div>
      {ACTION_GROUPS.map((group) => (
        <div key={group.key} className="sa-canvas-palette__group">
          <div className="sa-canvas-palette__group-title">{group.label}</div>
          {group.items.map((type) => (
            <div
              key={type}
              className="sa-canvas-palette__item"
              draggable
              onDragStart={(event) => onDragStart(event, type)}
              onClick={() => onAdd(type)}
            >
              <span className="sa-canvas-palette__dot" data-group={group.key} />
              <span>{NODE_META[type].label}</span>
            </div>
          ))}
        </div>
      ))}
      <div className="sa-canvas-palette__hint">
        点击或拖入画布添加，新节点接到链路末尾；每个节点一进一出。
      </div>
    </aside>
  );
}
```

- [x] **Step 7: 新建画布编辑器**

创建 `frontend/src/components/smartaccessCanvas/CanvasEditor.jsx`：

```jsx
import React, { forwardRef, useCallback, useEffect, useImperativeHandle, useMemo, useRef } from "react";
import { message } from "antd";
import {
  Background,
  Controls,
  MarkerType,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  useReactFlow,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import StepNode from "./StepNode";
import { CanvasActionsContext } from "./canvasContext";
import {
  LAYOUT_GAP,
  NODE_MIME,
  applyConnection,
  applyDeletion,
  applySeq,
  autoLayout,
  buildInitialFlow,
  canConnect,
  graphToFlow,
  insertNodeAtEnd,
  removeNode,
  serializeGraph,
} from "./canvasModel";
import { isActionType } from "./nodeLibrary";

const NODE_TYPES = Object.fromEntries(
  [
    "start",
    "end",
    "click",
    "double_click",
    "type",
    "hotkey",
    "press_enter",
    "ocr",
    "wait",
  ].map((type) => [type, StepNode])
);

const DEFAULT_EDGE_OPTIONS = {
  type: "smoothstep",
  animated: true,
  markerEnd: { type: MarkerType.ArrowClosed },
};

const CanvasEditorInner = forwardRef(function CanvasEditorInner(
  { deviceId, initialGraph, readOnly, anchors, issues, onChange },
  ref
) {
  const initial = useMemo(
    () => (initialGraph ? graphToFlow(initialGraph) : buildInitialFlow()),
    [initialGraph]
  );
  const [nodes, setNodes, onNodesChange] = useNodesState(initial.nodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState(initial.edges);
  const { screenToFlowPosition, fitView } = useReactFlow();
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;

  useEffect(() => {
    setNodes((current) => applySeq(current, edges));
    onChangeRef.current?.(serializeGraph(deviceId, nodes, edges));
  }, [nodes, edges, deviceId, setNodes]);

  /**
   * 在指定位置添加节点；未指定位置时新节点落在结束节点原来的位置，
   * 结束节点右移（由 insertNodeAtEnd 完成）。
   *
   * Args:
   *     type: 动作类型。
   *     position: 坐标，可为空。
   */
  const addNode = useCallback(
    (type, position) => {
      if (!isActionType(type)) {
        return;
      }
      const endNode = nodes.find((node) => node.type === "end");
      const spot = position || {
        x: endNode?.position?.x ?? LAYOUT_GAP,
        y: endNode?.position?.y ?? 200,
      };
      const next = insertNodeAtEnd(nodes, edges, type, spot);
      setNodes(next.nodes);
      setEdges(next.edges);
    },
    [nodes, edges, setNodes, setEdges]
  );

  /**
   * 更新一个节点的数据。
   *
   * Args:
   *     nodeId: 节点 ID。
   *     patch: 数据补丁。
   */
  const updateNodeData = useCallback(
    (nodeId, patch) => {
      setNodes((current) =>
        current.map((node) =>
          node.id === nodeId ? { ...node, data: { ...(node.data || {}), ...patch } } : node
        )
      );
    },
    [setNodes]
  );

  /**
   * 删除一个动作节点并接回前后节点。
   *
   * Args:
   *     nodeId: 节点 ID。
   */
  const removeNodeById = useCallback(
    (nodeId) => {
      const next = removeNode(nodes, edges, nodeId);
      setNodes(next.nodes);
      setEdges(next.edges);
    },
    [nodes, edges, setNodes, setEdges]
  );

  /**
   * 建立一条连线；不满足单链规则时给出提示，并且不加边。
   *
   * 不设置 isValidConnection：React Flow 只在连线有效时才触发 onConnect，
   * 设了它这里的拒绝提示就永远走不到。拒绝的连线由本函数校验并丢弃。
   *
   * Args:
   *     connection: 含 source 与 target 的连线。
   */
  const onConnect = useCallback(
    (connection) => {
      const verdict = canConnect(nodes, edges, connection);
      if (!verdict.ok) {
        message.info(verdict.reason);
        return;
      }
      setEdges((current) => applyConnection(current, connection));
    },
    [nodes, edges, setEdges]
  );

  /**
   * 接管删除键：删连线只移除该连线；删节点走自动接回逻辑。
   *
   * Args:
   *     deletion: React Flow 传来的待删除节点与连线。
   *
   * Returns:
   *     固定返回 false，阻止 React Flow 的默认删除。
   */
  const onBeforeDelete = useCallback(
    (deletion) => {
      const next = applyDeletion(nodes, edges, deletion);
      setNodes(next.nodes);
      setEdges(next.edges);
      return false;
    },
    [nodes, edges, setNodes, setEdges]
  );

  /**
   * 从节点库拖入画布时在落点添加节点。
   *
   * Args:
   *     event: 拖放事件。
   */
  const onDrop = useCallback(
    (event) => {
      event.preventDefault();
      const type = event.dataTransfer.getData(NODE_MIME);
      if (readOnly || !isActionType(type)) {
        return;
      }
      addNode(type, screenToFlowPosition({ x: event.clientX, y: event.clientY }));
    },
    [addNode, readOnly, screenToFlowPosition]
  );

  useImperativeHandle(
    ref,
    () => ({
      addNode,
      autoLayout: () => setNodes((current) => autoLayout(current, edges)),
      fitView: (options) => fitView(options),
      focusNode: (nodeId) => {
        setNodes((current) =>
          current.map((node) => ({ ...node, selected: node.id === nodeId }))
        );
        fitView({ nodes: [{ id: nodeId }], duration: 400, maxZoom: 1 });
      },
    }),
    [addNode, edges, fitView, setNodes]
  );

  const contextValue = useMemo(
    () => ({
      updateNodeData,
      removeNode: removeNodeById,
      issues: issues || [],
      readOnly: Boolean(readOnly),
      anchors: anchors || null,
    }),
    [updateNodeData, removeNodeById, issues, readOnly, anchors]
  );

  return (
    <CanvasActionsContext.Provider value={contextValue}>
      <div className="sa-canvas-flow">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          onNodesChange={onNodesChange}
          onEdgesChange={onEdgesChange}
          nodeTypes={NODE_TYPES}
          defaultEdgeOptions={DEFAULT_EDGE_OPTIONS}
          onConnect={onConnect}
          onBeforeDelete={onBeforeDelete}
          onDrop={onDrop}
          onDragOver={(event) => {
            event.preventDefault();
            event.dataTransfer.dropEffect = "move";
          }}
          fitView
          fitViewOptions={{ padding: 0.25 }}
          minZoom={0.35}
          maxZoom={1.6}
          nodesDraggable={!readOnly}
          nodesConnectable={!readOnly}
          elementsSelectable
          deleteKeyCode={readOnly ? null : ["Backspace", "Delete"]}
        >
          <Background gap={22} />
          <Controls showInteractive={false} />
          <MiniMap pannable zoomable />
        </ReactFlow>
      </div>
    </CanvasActionsContext.Provider>
  );
});

const CanvasEditor = forwardRef(function CanvasEditor(props, ref) {
  return (
    <ReactFlowProvider>
      <CanvasEditorInner {...props} ref={ref} />
    </ReactFlowProvider>
  );
});

export default CanvasEditor;
```

- [x] **Step 8: 新建画布样式**

创建 `frontend/src/styles/smartaccess-canvas.css`：

```css
.sa-canvas-page {
  position: fixed;
  inset: 0;
  z-index: 100;
  display: flex;
  flex-direction: column;
  background: #f4f6fa;
}

.sa-canvas-topbar {
  display: flex;
  align-items: center;
  gap: 12px;
  height: 56px;
  padding: 0 16px;
  background: #fff;
  border-bottom: 1px solid #e5e8ef;
}

.sa-canvas-topbar__spacer {
  flex: 1;
}

.sa-canvas-body {
  display: flex;
  flex: 1;
  min-height: 0;
}

.sa-canvas-palette {
  width: 208px;
  padding: 12px;
  overflow-y: auto;
  background: #fff;
  border-right: 1px solid #e5e8ef;
}

.sa-canvas-palette__title {
  margin-bottom: 8px;
  font-weight: 600;
}

.sa-canvas-palette__group {
  margin-bottom: 12px;
}

.sa-canvas-palette__group-title {
  margin-bottom: 6px;
  font-size: 12px;
  color: #6b7280;
}

.sa-canvas-palette__item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 10px;
  margin-bottom: 4px;
  font-size: 13px;
  background: #f7f8fc;
  border: 1px solid transparent;
  border-radius: 8px;
  cursor: grab;
}

.sa-canvas-palette__item:hover {
  border-color: #1f5eff;
}

.sa-canvas-palette__dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #0d4f8c;
}

.sa-canvas-palette__dot[data-group="input"] {
  background: #c2410c;
}

.sa-canvas-palette__dot[data-group="vision"] {
  background: #6d28d9;
}

.sa-canvas-palette__dot[data-group="flow"] {
  background: #0f766e;
}

.sa-canvas-palette__hint {
  margin-top: 12px;
  font-size: 12px;
  line-height: 1.6;
  color: #9ca3af;
}

.sa-canvas-canvas {
  flex: 1;
  min-width: 0;
}

.sa-canvas-flow {
  width: 100%;
  height: 100%;
}

.sa-canvas-terminal {
  padding: 6px 14px;
  font-size: 12px;
  color: #fff;
  background: #0f766e;
  border-radius: 999px;
}

.sa-canvas-node {
  width: 268px;
  font-size: 12px;
  background: #fff;
  border: 1px solid #d9dde6;
  border-radius: 10px;
  box-shadow: 0 2px 8px rgba(31, 41, 55, 0.06);
}

.sa-canvas-node.is-selected {
  border-color: #1f5eff;
  box-shadow: 0 0 0 2px rgba(31, 94, 255, 0.18);
}

.sa-canvas-node.has-error {
  border-color: #ff4d4f;
}

.sa-canvas-node__header {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 10px;
}

.sa-canvas-node__badge {
  flex: none;
  padding: 1px 6px;
  font-size: 11px;
  color: #1f5eff;
  background: #eef3ff;
  border-radius: 6px;
}

.sa-canvas-node__summary {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sa-canvas-node__seq {
  flex: none;
  min-width: 18px;
  padding: 0 5px;
  font-size: 11px;
  color: #fff;
  text-align: center;
  background: #1f2937;
  border-radius: 9px;
}

.sa-canvas-node__close {
  flex: none;
  padding: 0;
  color: #9ca3af;
  background: transparent;
  border: 0;
  cursor: pointer;
}

.sa-canvas-node__close:hover {
  color: #ff4d4f;
}

.sa-canvas-node__issue {
  padding: 2px 10px;
  font-size: 12px;
  color: #cf1322;
}

.sa-canvas-node__form {
  padding: 4px 10px 10px;
  border-top: 1px solid #eef0f5;
}

.sa-canvas-field {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 6px;
}

.sa-canvas-field__label {
  flex: none;
  width: 92px;
  color: #4b5563;
}

.sa-canvas-field__control {
  flex: 1;
  min-width: 0;
}

.sa-canvas-validation {
  position: absolute;
  bottom: 18px;
  left: 50%;
  padding: 6px 16px;
  font-size: 13px;
  color: #0f766e;
  background: #fff;
  border: 1px solid #b7e4dd;
  border-radius: 999px;
  transform: translateX(-50%);
  box-shadow: 0 4px 12px rgba(31, 41, 55, 0.08);
}

.sa-canvas-validation.has-issues {
  color: #cf1322;
  border-color: #ffccc7;
}

.sa-canvas-picker__group-title {
  margin: 12px 0 6px;
  font-weight: 600;
}

.sa-canvas-picker__list {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}

.sa-canvas-picker__item {
  padding: 10px 12px;
  background: #f7f8fc;
  border: 1px solid transparent;
  border-radius: 8px;
  cursor: pointer;
}

.sa-canvas-picker__item.is-selected {
  border-color: #1f5eff;
}

.sa-canvas-picker__item.is-disabled {
  color: #9ca3af;
  cursor: not-allowed;
}

.sa-canvas-picker__name {
  font-weight: 600;
}

.sa-canvas-picker__meta {
  margin: 2px 0 6px;
  font-size: 12px;
  color: #6b7280;
}

.sa-canvas-picker__empty {
  grid-column: 1 / -1;
  padding: 12px;
  font-size: 12px;
  color: #9ca3af;
}

.react-flow__handle.sa-canvas-handle {
  width: 10px;
  height: 10px;
  background: #1f5eff;
}
```

- [x] **Step 9: 构建确认**

```bash
cd /e/github_project/SpecLabOS/frontend && npm run build
```

预期：构建成功。

- [x] **Step 10: 提交**

```bash
cd /e/github_project/SpecLabOS && git add frontend/package.json frontend/package-lock.json frontend/src/components/smartaccessCanvas frontend/src/styles/smartaccess-canvas.css
git commit -m "画布组件：React Flow 编辑器、节点卡片与节点内表单" -m "- 引入 @xyflow/react，单链连线规则在连线时拦截
- 动作节点选中后展开表单，递增规则进二级弹窗
- 节点库按动作分组，支持点击与拖入
- 删除中间节点自动接回前后节点"
```

---

### Task 7: 画板页、选设备、保存与路由

**Files:**
- Create: `frontend/src/components/smartaccessCanvas/DevicePicker.jsx`
- Create: `frontend/src/components/smartaccessCanvas/SaveTemplateDialog.jsx`
- Create: `frontend/src/pages/SmartAccessCanvasPage.jsx`
- Modify: `frontend/src/router.jsx`

**Interfaces:**
- Consumes: 任务 4 的四个接口函数与路由约定；任务 6 的 `CanvasEditor`、`NodePalette`
- Produces:
  - 路由 `/smartaccess-canvas/:templateId/:version?/:mode?`（`templateId` 为 `new` 表示新建；`mode` 取 `edit` 或 `view`，缺省为 `view`）
  - `SmartAccessCanvasPage`（默认导出）

- [x] **Step 1: 新建选设备弹窗**

创建 `frontend/src/components/smartaccessCanvas/DevicePicker.jsx`：

```jsx
import React, { useEffect, useState } from "react";
import { Modal, Spin, Tag, Typography, message } from "antd";
import {
  fetchSmartAccessDevices,
} from "../../services/smartaccessCanvasApi";
import { fetchDevices } from "../../services/deviceApi";

/**
 * 新建工作流的第一步：选设备。SmartAccess 接入的可用，API 接入的置灰。
 *
 * Args:
 *     props.open: 是否显示。
 *     props.onCancel: 取消回调。
 *     props.onConfirm: 确认回调，参数为选中的 SmartAccess 设备。
 *
 * Returns:
 *     弹窗元素。
 */
export default function DevicePicker({ open, onCancel, onConfirm }) {
  const [saDevices, setSaDevices] = useState([]);
  const [apiDevices, setApiDevices] = useState([]);
  const [loading, setLoading] = useState(false);
  const [selectedId, setSelectedId] = useState("");

  useEffect(() => {
    if (!open) {
      return undefined;
    }
    let cancelled = false;
    setLoading(true);
    Promise.allSettled([
      fetchSmartAccessDevices(),
      fetchDevices({ includeSmartAccess: false }),
    ])
      .then(([saResult, apiResult]) => {
        if (cancelled) {
          return;
        }
        setSaDevices(saResult.status === "fulfilled" ? saResult.value : []);
        setApiDevices(apiResult.status === "fulfilled" ? apiResult.value : []);
        if (saResult.status === "rejected") {
          message.error("SmartAccess 设备列表加载失败");
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [open]);

  const selected = saDevices.find((item) => item.device_id === selectedId) || null;

  return (
    <Modal
      title="选择设备"
      open={open}
      onCancel={onCancel}
      okText="开始编排"
      okButtonProps={{ disabled: !selected }}
      onOk={() => onConfirm(selected)}
      width={640}
      destroyOnClose
    >
      <Typography.Paragraph type="secondary">
        先选一台设备，画布里的视图与锚点来自它在站端发布的锚点配置。
      </Typography.Paragraph>
      <Spin spinning={loading}>
        <div className="sa-canvas-picker__group-title">SmartAccess 接入</div>
        <div className="sa-canvas-picker__list">
          {saDevices.length === 0 && !loading ? (
            <div className="sa-canvas-picker__empty">
              还没有已发布的设备，请先在 SmartAccess 站端的设备接入页点「发布」
            </div>
          ) : null}
          {saDevices.map((item) => {
            const disabled = !item.anchors_revision;
            const className = [
              "sa-canvas-picker__item",
              disabled ? "is-disabled" : "",
              selectedId === item.device_id ? "is-selected" : "",
            ]
              .filter(Boolean)
              .join(" ");
            return (
              <div
                key={item.device_id}
                className={className}
                onClick={() => {
                  if (!disabled) {
                    setSelectedId(item.device_id);
                  }
                }}
              >
                <div className="sa-canvas-picker__name">{item.name || item.device_id}</div>
                <div className="sa-canvas-picker__meta">
                  执行端 {item.node_id || "--"}
                </div>
                {disabled ? (
                  <Tag>未发布锚点配置，请在站端重新发布</Tag>
                ) : (
                  <Tag color="blue">锚点已发布</Tag>
                )}
              </div>
            );
          })}
        </div>
        <div className="sa-canvas-picker__group-title">API 接入</div>
        <div className="sa-canvas-picker__list">
          {apiDevices.length === 0 && !loading ? (
            <div className="sa-canvas-picker__empty">没有 API 接入的设备</div>
          ) : null}
          {apiDevices.map((item) => (
            <div key={item.key} className="sa-canvas-picker__item is-disabled">
              <div className="sa-canvas-picker__name">{item.name}</div>
              <Tag>后续支持</Tag>
            </div>
          ))}
        </div>
      </Spin>
    </Modal>
  );
}
```

- [x] **Step 2: 新建保存弹窗**

创建 `frontend/src/components/smartaccessCanvas/SaveTemplateDialog.jsx`：

```jsx
import React, { useEffect, useState } from "react";
import { Form, Input, Modal } from "antd";

const TEMPLATE_ID_PATTERN = /^[\p{L}\p{N}_\-]{2,64}$/u;
const TEMPLATE_VERSION_PATTERN = /^[A-Za-z0-9_.\-]{1,32}$/;

/**
 * 按名称生成模板 ID：保留中英文、数字、-、_，其余换成 -。
 *
 * Args:
 *     name: 工作流名称。
 *
 * Returns:
 *     模板 ID；名称里没有可用字符时回退为带时间戳的默认值。
 */
function slugify(name) {
  const cleaned = String(name || "")
    .replace(/[^\p{L}\p{N}_-]/gu, "-")
    .replace(/-+/g, "-")
    .replace(/^-|-$/g, "");
  return cleaned.slice(0, 64) || `workflow-${Date.now()}`;
}

/**
 * 计算下一个版本：三段数字版本升补丁号，其余追加 .1。
 *
 * Args:
 *     version: 当前版本。
 *
 * Returns:
 *     建议的下一个版本。
 */
function bumpVersion(version) {
  const parts = String(version || "").split(".");
  if (parts.length === 3 && parts.every((part) => /^\d+$/.test(part))) {
    parts[2] = String(Number(parts[2]) + 1);
    return parts.join(".");
  }
  return `${version}.1`;
}

/**
 * 保存弹窗：填写名称、模板 ID、版本与备注。
 *
 * Args:
 *     props.open: 是否显示。
 *     props.isNew: 是否按新模板保存（新建或另存）；为 false 时模板 ID 不可改。
 *     props.template: 另存或编辑时参照的模板详情，可为空。
 *     props.saving: 保存中。
 *     props.onCancel: 取消回调。
 *     props.onOk: 确认回调，参数为表单值。
 *
 * Returns:
 *     弹窗元素。
 */
export default function SaveTemplateDialog({
  open,
  isNew,
  template,
  saving,
  onCancel,
  onOk,
}) {
  const [form] = Form.useForm();
  const [idTouched, setIdTouched] = useState(false);

  useEffect(() => {
    if (!open) {
      return;
    }
    setIdTouched(false);
    if (isNew) {
      form.setFieldsValue({
        name: template?.name ? `${template.name}副本` : "",
        template_id: "",
        template_version: "1.0.0",
        remark: "",
      });
    } else {
      form.setFieldsValue({
        name: template?.name || "",
        template_id: template?.template_id || "",
        template_version: bumpVersion(template?.template_version),
        remark: "",
      });
    }
  }, [open, isNew, template, form]);

  return (
    <Modal
      title="保存工作流"
      open={open}
      onCancel={onCancel}
      okText="保存"
      confirmLoading={saving}
      onOk={async () => {
        const values = await form.validateFields();
        onOk(values);
      }}
      destroyOnClose
    >
      <Form form={form} layout="vertical" style={{ marginTop: 16 }}>
        <Form.Item name="name" label="名称" rules={[{ required: true, message: "请输入名称" }]}>
          <Input
            onChange={(event) => {
              if (isNew && !idTouched) {
                form.setFieldValue("template_id", slugify(event.target.value));
              }
            }}
          />
        </Form.Item>
        <Form.Item
          name="template_id"
          label="模板 ID"
          extra="中文、字母、数字、-、_，2 到 64 个字符；站端会把它当作目录名"
          rules={[
            { required: true, message: "请输入模板 ID" },
            { pattern: TEMPLATE_ID_PATTERN, message: "只允许中文、字母、数字、-、_" },
          ]}
        >
          <Input disabled={!isNew} onChange={() => setIdTouched(true)} />
        </Form.Item>
        <Form.Item
          name="template_version"
          label="版本"
          extra={
            isNew ? "首次保存默认 1.0.0" : "每次保存生成新版本，云端模板的版本不可覆盖"
          }
          rules={[
            { required: true, message: "请输入版本" },
            { pattern: TEMPLATE_VERSION_PATTERN, message: "只允许字母、数字、.、-、_" },
          ]}
        >
          <Input />
        </Form.Item>
        <Form.Item name="remark" label="备注">
          <Input.TextArea rows={2} />
        </Form.Item>
      </Form>
    </Modal>
  );
}
```

- [x] **Step 3: 新建画板页**

创建 `frontend/src/pages/SmartAccessCanvasPage.jsx`：

```jsx
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Alert, Button, Space, Spin, Tag, Typography, message } from "antd";
import {
  ApartmentOutlined,
  ArrowLeftOutlined,
  CheckCircleOutlined,
  CompressOutlined,
  SaveOutlined,
} from "@ant-design/icons";
import CanvasEditor from "../components/smartaccessCanvas/CanvasEditor";
import DevicePicker from "../components/smartaccessCanvas/DevicePicker";
import NodePalette from "../components/smartaccessCanvas/NodePalette";
import SaveTemplateDialog from "../components/smartaccessCanvas/SaveTemplateDialog";
import {
  NODE_MIME,
  localValidate,
  workflowToGraph,
} from "../components/smartaccessCanvas/canvasModel";
import { fetchSmartAccessTemplateDetail } from "../services/smartaccessApi";
import {
  fetchSmartAccessDevice,
  saveSmartAccessCanvasTemplate,
  validateSmartAccessCanvas,
} from "../services/smartaccessCanvasApi";
import "../styles/smartaccess-canvas.css";

const TEMPLATES_ROUTE = "/workflows/smartaccess-templates";

/**
 * 从接口错误里取一句可读提示。
 *
 * Args:
 *     error: axios 请求异常对象。
 *     fallback: 兜底提示。
 *
 * Returns:
 *     可读的错误文本。
 */
function errorText(error, fallback) {
  const detail = error?.response?.data?.detail;
  if (typeof detail === "string" && detail.trim()) {
    return detail;
  }
  if (detail && typeof detail === "object" && typeof detail.message === "string") {
    return detail.message;
  }
  if (Array.isArray(detail) && detail.length > 0) {
    return (
      detail.map((item) => item?.message || "").filter(Boolean).join("；") || fallback
    );
  }
  return fallback;
}

/**
 * 拼出画板路由。
 *
 * Args:
 *     templateId: 模板 ID。
 *     version: 模板版本。
 *     mode: edit 或 view。
 *     sourceDeviceId: 模板所在执行端 ID。
 *
 * Returns:
 *     画板路由地址。
 */
function canvasRoute(templateId, version, mode, sourceDeviceId) {
  const base = `/smartaccess-canvas/${encodeURIComponent(
    templateId
  )}/${encodeURIComponent(version)}/${mode}`;
  return `${base}?source_device_id=${encodeURIComponent(sourceDeviceId || "")}`;
}

/**
 * SmartAccess 工作流画板页：新建、编辑、只读查看与另存云端模板。
 *
 * Returns:
 *     全屏画板。
 */
export default function SmartAccessCanvasPage() {
  const params = useParams();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const templateIdParam = params.templateId || "new";
  const versionParam = params.version || "";
  const mode = params.mode || "view";
  const sourceDeviceId = searchParams.get("source_device_id") || undefined;
  const isCopy = searchParams.get("copy") === "1";
  const isCreating = templateIdParam === "new";

  const [loading, setLoading] = useState(!isCreating);
  const [loadError, setLoadError] = useState("");
  const [detail, setDetail] = useState(null);
  const [title, setTitle] = useState("新建工作流");
  const [device, setDevice] = useState(null);
  const [initialGraph, setInitialGraph] = useState(null);
  const [graph, setGraph] = useState(null);
  const [serverIssues, setServerIssues] = useState([]);
  const [serverOk, setServerOk] = useState(null);
  const [unsupported, setUnsupported] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(isCreating);
  const [saveOpen, setSaveOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const editorRef = useRef(null);

  const editable = !unsupported && (isCreating || isCopy || mode === "edit");

  useEffect(() => {
    if (isCreating) {
      return undefined;
    }
    let cancelled = false;
    setLoading(true);
    (async () => {
      try {
        const data = await fetchSmartAccessTemplateDetail(
          templateIdParam,
          versionParam,
          sourceDeviceId
        );
        const deviceData = await fetchSmartAccessDevice(data.anchor_profile);
        if (cancelled) {
          return;
        }
        let flow = null;
        let flagged = false;
        if (data.layout && Array.isArray(data.layout.nodes)) {
          flow = data.layout;
        } else {
          const converted = workflowToGraph(data.workflow);
          flow = {
            format: "sa-canvas/v1",
            device_id: data.anchor_profile,
            nodes: converted.nodes,
            edges: converted.edges,
          };
          flagged = converted.unsupported;
        }
        setDetail(data);
        setTitle(data.name || data.template_id);
        setDevice(deviceData);
        setInitialGraph(flow);
        setUnsupported(flagged);
        setLoadError("");
      } catch (error) {
        if (!cancelled) {
          setLoadError(errorText(error, "模板或设备加载失败"));
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [isCreating, templateIdParam, versionParam, sourceDeviceId]);

  const handleGraphChange = useCallback((next) => setGraph(next), []);

  const localIssues = useMemo(
    () =>
      graph && device ? localValidate(graph.nodes, graph.edges, device.anchors) : [],
    [graph, device]
  );
  const issues = useMemo(() => {
    const seen = new Set(
      localIssues.map((issue) => `${issue.node_id}|${issue.field}`)
    );
    return [
      ...localIssues,
      ...serverIssues.filter(
        (issue) => !seen.has(`${issue.node_id}|${issue.field}`)
      ),
    ];
  }, [localIssues, serverIssues]);
  const structureIssue = issues.find((issue) => !issue.field) || null;

  /**
   * 选定设备后加载其锚点配置。
   *
   * Args:
   *     candidate: 选中的设备。
   */
  async function handleDeviceChosen(candidate) {
    setPickerOpen(false);
    setLoading(true);
    try {
      const deviceData = await fetchSmartAccessDevice(candidate.device_id);
      setDevice(deviceData);
      setInitialGraph(null);
      setLoadError("");
    } catch (error) {
      message.error(errorText(error, "设备详情加载失败"));
      setPickerOpen(true);
    } finally {
      setLoading(false);
    }
  }

  /**
   * 调服务端按设备锚点校验，返回是否通过。
   *
   * Returns:
   *     校验通过返回 true。
   */
  async function handleValidate() {
    if (!graph || !device) {
      return false;
    }
    try {
      const result = await validateSmartAccessCanvas(device.device_id, graph);
      setServerIssues(result.issues || []);
      setServerOk(result.ok);
      if (result.ok) {
        message.success("校验通过");
      } else {
        message.warning(`发现 ${result.issues.length} 个问题`);
      }
      return result.ok;
    } catch (error) {
      message.error(errorText(error, "校验失败"));
      return false;
    }
  }

  /**
   * 点「保存」：先校验，通过后才弹出保存窗口。
   */
  async function handleSaveClick() {
    if (localIssues.length > 0) {
      message.warning("请先处理画布上标红的问题");
      return;
    }
    if (await handleValidate()) {
      setSaveOpen(true);
    }
  }

  /**
   * 保存为新模板或新版本，成功后跳到该版本的编辑地址。
   *
   * Args:
   *     values: 保存窗口的表单值。
   */
  async function handleSave(values) {
    setSaving(true);
    try {
      const saved = await saveSmartAccessCanvasTemplate({
        template_id: values.template_id.trim(),
        template_version: values.template_version.trim(),
        device_id: device.device_id,
        name: values.name.trim(),
        remark: values.remark?.trim() || "",
        graph,
      });
      message.success(`已保存 ${saved.template_id}@${saved.template_version}`);
      setSaveOpen(false);
      navigate(
        canvasRoute(
          saved.template_id,
          saved.template_version,
          "edit",
          saved.source_device_id
        ),
        { replace: true }
      );
    } catch (error) {
      const detailBody = error?.response?.data?.detail;
      if (error?.response?.status === 409 && detailBody?.next_version) {
        message.warning(`版本已存在，建议改为 ${detailBody.next_version}`);
      } else if (error?.response?.status === 422 && Array.isArray(detailBody)) {
        setServerIssues(detailBody);
        message.warning("校验未通过，请按提示修改");
      } else {
        message.error(errorText(error, "保存失败"));
      }
    } finally {
      setSaving(false);
    }
  }

  /**
   * 从只读视图进入另存为云端副本。
   */
  function startCopy() {
    navigate(
      `${canvasRoute(
        detail.template_id,
        detail.template_version,
        "edit",
        detail.source_device_id
      )}&copy=1`
    );
  }

  /**
   * 节点库开始拖拽时登记动作类型。
   *
   * Args:
   *     event: 拖拽事件。
   *     type: 动作类型。
   */
  function handlePaletteDragStart(event, type) {
    event.dataTransfer.setData(NODE_MIME, type);
    event.dataTransfer.effectAllowed = "move";
  }

  const editorKey = `${templateIdParam}:${versionParam}:${device?.device_id || ""}`;

  return (
    <div className="sa-canvas-page">
      <header className="sa-canvas-topbar">
        <Button
          type="text"
          icon={<ArrowLeftOutlined />}
          onClick={() => navigate(TEMPLATES_ROUTE)}
        >
          返回
        </Button>
        <Typography.Title level={5} style={{ margin: 0 }}>
          {title}
        </Typography.Title>
        {detail ? (
          <Tag color="blue">
            {detail.template_id}@{detail.template_version}
          </Tag>
        ) : editable ? (
          <Tag>未保存</Tag>
        ) : null}
        {device ? (
          <Typography.Text type="secondary">
            设备：{device.name || device.device_id}
          </Typography.Text>
        ) : null}
        <div className="sa-canvas-topbar__spacer" />
        <Space>
          {editable && (
            <Button
              icon={<ApartmentOutlined />}
              onClick={() => editorRef.current?.autoLayout()}
            >
              自动布局
            </Button>
          )}
          <Button
            icon={<CompressOutlined />}
            onClick={() => editorRef.current?.fitView({ padding: 0.25, duration: 300 })}
          >
            适配画布
          </Button>
          {editable && (
            <Button icon={<CheckCircleOutlined />} onClick={handleValidate}>
              校验
            </Button>
          )}
          {!editable && (
            <Button
              type="primary"
              disabled={unsupported}
              title={unsupported ? "该模板含画布无法表达的内容" : ""}
              onClick={startCopy}
            >
              另存为云端副本
            </Button>
          )}
          {editable && (
            <Button onClick={() => navigate(TEMPLATES_ROUTE)}>取消</Button>
          )}
          {editable && (
            <Button type="primary" icon={<SaveOutlined />} onClick={handleSaveClick}>
              保存
            </Button>
          )}
        </Space>
      </header>
      {unsupported && (
        <Alert
          type="warning"
          showIcon
          style={{ borderRadius: 0 }}
          message="该模板含有画布无法表达的内容，这里只是简化展示，不能另存为云端副本。"
        />
      )}
      <div className="sa-canvas-body">
        {editable && device ? (
          <NodePalette
            onAdd={(type) => editorRef.current?.addNode(type)}
            onDragStart={handlePaletteDragStart}
          />
        ) : null}
        <main className="sa-canvas-canvas">
          {loading ? (
            <div className="sa-canvas-center">
              <Spin />
            </div>
          ) : loadError ? (
            <Alert type="error" showIcon message={loadError} />
          ) : device ? (
            <CanvasEditor
              key={editorKey}
              ref={editorRef}
              deviceId={device.device_id}
              initialGraph={initialGraph}
              readOnly={!editable}
              anchors={device.anchors}
              issues={issues}
              onChange={handleGraphChange}
            />
          ) : null}
        </main>
      </div>
      {editable && device && graph ? (
        <div
          className={`sa-canvas-validation${issues.length ? " has-issues" : ""}`}
          role="status"
          style={{ cursor: issues.length ? "pointer" : "default" }}
          onClick={() => {
            const target = issues.find((issue) => issue.node_id);
            if (target) {
              editorRef.current?.focusNode(target.node_id);
            }
          }}
        >
          {structureIssue
            ? structureIssue.message
            : issues.length
              ? `${issues.length} 个配置问题，点此定位到问题节点`
              : serverOk
                ? "校验通过"
                : serverOk === false
                  ? "服务端校验未通过，请重试"
                  : "链路完整，点「校验」按设备锚点检查"}
        </div>
      ) : null}
      <DevicePicker
        open={pickerOpen}
        onCancel={() => {
          setPickerOpen(false);
          if (!device) {
            navigate(TEMPLATES_ROUTE);
          }
        }}
        onConfirm={handleDeviceChosen}
      />
      <SaveTemplateDialog
        open={saveOpen}
        isNew={isCreating || isCopy}
        template={detail}
        saving={saving}
        onCancel={() => setSaveOpen(false)}
        onOk={handleSave}
      />
    </div>
  );
}
```

在 `frontend/src/styles/smartaccess-canvas.css` 末尾追加（画布居中的加载态）：

```css
.sa-canvas-center {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
}
```

- [x] **Step 4: 路由接入全屏画板**

修改 `frontend/src/router.jsx`。

在页面懒加载声明里加一行：

```jsx
const SmartAccessCanvasPage = lazy(() => import("./pages/SmartAccessCanvasPage"));
```

把 `ProtectedShell` 替换为下面两个组件（`RequireAuth` 放在 `ProtectedShell` 之前）：

```jsx
/**
 * 登录校验守卫：只校验登录状态，不套应用外壳。
 *
 * Args:
 *     children: 通过校验后渲染的页面。
 *
 * Returns:
 *     已登录时返回子页面，否则跳转登录页。
 */
function RequireAuth({ children }) {
  const location = useLocation();
  const { initialized, isAuthenticated } = useAuth();

  if (!initialized) {
    return (
      <section className="auth-loading">
        <p>正在校验登录状态...</p>
      </section>
    );
  }
  if (!isAuthenticated) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }
  return children;
}

/**
 * 业务页面鉴权守卫。
 *
 * Returns:
 *     已登录时返回主布局，否则跳转登录页。
 */
function ProtectedShell() {
  return (
    <RequireAuth>
      <AppShell />
    </RequireAuth>
  );
}
```

在路由表的 `"/"` 那一项之后追加一项：

```jsx
  {
    path: "/smartaccess-canvas/:templateId/:version?/:mode?",
    element: (
      <RequireAuth>{withSuspense(<SmartAccessCanvasPage />)}</RequireAuth>
    ),
  },
```

- [x] **Step 5: 构建**

```bash
cd /e/github_project/SpecLabOS/frontend && npm run build
```

预期：构建成功。

- [x] **Step 6: 提交**

```bash
cd /e/github_project/SpecLabOS && git add frontend/src/components/smartaccessCanvas/DevicePicker.jsx frontend/src/components/smartaccessCanvas/SaveTemplateDialog.jsx frontend/src/pages/SmartAccessCanvasPage.jsx frontend/src/router.jsx frontend/src/styles/smartaccess-canvas.css
git commit -m "画板页：选设备、编排、校验、保存与只读查看" -m "- 新增全屏画板路由，隐藏侧边栏
- 新建时先选设备，区分 SmartAccess 接入与 API 接入
- 保存前先按设备锚点校验，云端模板每次保存生成新版本
- 站端模板可只读查看，并另存为云端副本"
```

---

### Task 8: 平台侧手工走查

**Files:**
- 无新增代码；发现问题回到对应任务修复后重新走查

**Interfaces:**
- Consumes: 任务 1 到 7 的全部功能
- Produces: 走查结论（SmartAccess 侧计划的本机联调依赖这里的结论）

- [x] **Step 1: 启动服务并准备数据**

```bash
cd /e/github_project/SpecLabOS/backend && conda run -n SpecLabOS python main.py
cd /e/github_project/SpecLabOS/frontend && npm run dev
```

用接口直接造一台带锚点的设备（SmartAccess 侧的发布改造在另一个计划里，可能还没合入）：

```bash
curl -s --noproxy '*' -X POST http://127.0.0.1:8000/api/smartaccess/devices/sync \
  -H "Authorization: Bearer $SPECLABOS_API_KEY" \
  -H "Content-Type: application/json" \
  --data-binary @- <<'EOF'
{"device_id":"dev-walkthrough","node_id":"pc-workstation","name":"走查设备",
 "anchors_revision":"sha256:walkthrough-1",
 "anchors":{"profile_id":"dev-walkthrough","views":[{"view_id":"main","anchors":[{"id":"开始按钮"},{"id":"样品编号"}]}]}}
EOF
```

`SPECLABOS_API_KEY` 取本机 `.env` 里的静态令牌（与 SmartAccess 站端用的同一个）。鉴权关闭的本地环境可以不带 `Authorization` 头。

- [x] **Step 2: 走查新建与保存**

用 playwright-cli 打开 `http://127.0.0.1:5173` 并登录，逐项确认：

- 工作流中心 → SmartAccess 模板：「新建工作流」→ 选设备弹窗里「走查设备」可选，API 接入的设备置灰并标「后续支持」。
- 选定后进入画布，只有开始与结束两个节点且已相连。
- 从节点库点「单击」「输入」「OCR 识别」「等待」，四个节点依次接到链路末尾，带执行序号 1 到 4。
- 点选「单击」节点展开表单：视图只有 `main`，锚点下拉有「开始按钮」「样品编号」；选一个锚点。
- 「输入」节点不填输入值，底部校验条显示问题数，节点标红；填上 `{input}` 后问题消失。
- 试图把「开始」直接连到最后一个节点：被拒绝并有提示。
- 删除中间的「OCR 识别」节点（节点右上角叉），前后节点自动相连。
- 选中中间一个节点按 Backspace：节点消失，前后节点自动相连（与点叉的效果一致）。
- 把一个节点的出线拖到已有入线的节点上松手：出现一句提示，画布上没有新增连线。
- 从节点库点击添加的节点落在结束节点原来的位置，结束节点右移，两者不重叠。
- 点「自动布局」「适配画布」正常。
- 点「保存」→ 填名称「走查流程」，模板 ID 自动生成 → 保存成功，地址栏变为该版本的 `edit` 地址，顶栏出现版本徽标。

- [x] **Step 3: 走查列表、下发与只读**

- 返回模板列表：新模板「来源」为「云端创建」，操作里有编辑、下发、删除。
- 点「下发」：抽屉里默认执行端为 `pc-workstation`；发起运行后，`GET /api/smartaccess/runs` 最新一条的 `template_source` 为 `web`。
- 点「编辑」回到画布，改一个节点后保存：版本自动变为 `1.0.1`，旧版本 `1.0.0` 仍在列表里。
- 手动把保存窗口的版本改回 `1.0.0` 再保存：提示「版本已存在，建议改为 1.0.2」。
- 用接口把设备重新同步一次并把 `anchors_revision` 改成 `sha256:walkthrough-2`：列表里该模板出现「待复核」。
- 对一条站端发布的模板点「查看」：只读画板按步骤铺成一行，表单不可改，顶栏只有「另存为云端副本」；点它进入编辑态，保存后生成一条云端模板。

- [x] **Step 4: 走查控制台**

playwright-cli 的 `console` 里没有报错；画布内表单输入时画布不跟着拖动或缩放。

- [x] **Step 5: 回归全量后端测试**

```bash
cd /e/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest -q
```

预期：全部 PASS。

- [x] **Step 6: 勾选计划并提交**

把本计划里已完成的步骤勾选为 `- [x]`，然后：

```bash
cd /e/github_project/SpecLabOS && git add docs/superpowers/plans/2026-12-07-smartaccess-canvas-workflow.md
git commit -m "文档：勾选画布编排实施计划的完成项"
```

---

## 附录 A：整分支最终审查后的修复（2026-12-08）

最终审查结论为「修复后可合并」，两条 Important 均由控制器裁决采纳，并顺带收掉几处同一改动面上的小项。本节记录修复内容，作为对上文各任务的补充；上文已勾选的步骤不回改。

### A.1 标识校验按整串匹配（Important 1）

`backend/app/services/smartaccess_canvas_service.py` 的 `save`：

- `TEMPLATE_ID_PATTERN` / `TEMPLATE_VERSION_PATTERN` 改用 `fullmatch`（Python 的 `$` 会匹配尾换行之前的位置，`"ab\n"` 此前能通过）。
- 版本额外拒绝 `.`、`..` 与以 `.` 结尾的值；模板 ID 额外拒绝保留字 `new`（与画板路由 `/smartaccess-canvas/new` 冲突）。
- 画布 JSON 的 `device_id` 必须等于请求的 `device_id`，否则 400（此前 `graph_to_workflow` 取的是画布里的值，直接调接口会存下 `anchor_profile` 为空的不可变版本）。

### A.2 递增规则与站端对齐（Important 2）

`_validate_type_node` 在键白名单之后调用新增的 `_validate_increment_rule(rule, node)`，问题记在 `incrementRule` 字段：

- `start` ≥ 0、`width` ≥ 1、`min_value` / `max_value` ≥ 0 且必须是整数（布尔值不算）；
- `sequence_key`、`date_format` 非空；
- `max_value` ≥ `min_value`（未填时取 `start`）；开启 `cycle` 必须有 `max_value`；
- `pattern` 必须能被 `string.Formatter` 解析，必须包含 `{counter}`，占位符只能是 `device_id`、`author`、`date`、`counter`、`workflow_id`、`workflow_name`、`session`，计数占位符的格式只能是 `0?\d*d`。

对应站端：契约 `WorkflowIncrementRule`（`workflow.py`）会直接拒绝前两类；占位符错误则要到编排器渲染时才抛 `KeyError` / `ValueError`，那时前序步骤已在仪器软件上真实执行。前端的 `IncrementRuleDialog` 给「最大值」与「循环」加同样的规则做即时提示。

### A.3 顺带收掉的小项

- 站端「发布模板」不能覆盖云端创建的模板：`SmartAccessRepository.publish_template` 发现已有记录 `source == "web"` 时抛 `SmartAccessTemplateVersionExists`，服务层映射为 409。站端自己发布的模板仍允许覆盖同一版本。
- OCR 匹配方式去掉「不判断」选项（`nodeLibrary.js` 的 `OCR_MATCH_MODES`）：站端会把 OCR 的 `none` 改写成 `not_empty`，选项与实际行为不符。后端仍接受 `none`。
- 保存窗口（`SaveTemplateDialog.jsx`）的版本正则同步拒绝 `.`、`..`，模板 ID 拒绝保留字 `new`。

### A.4 测试与验证

- `tests/test_smartaccess_canvas_service.py`：递增规则的 9 组非法取值各报 `incrementRule`；一组完整合法规则通过。
- `tests/test_smartaccess_routes.py`：不安全标识参数化补 `("ab\n", "1.0.0")`、`("ok", "..")`、`("ok", ".")`、`("ok.", "1.0.0")`、`("new", "1.0.0")`；新增画布设备不一致 400、`/canvas/save` 无 control 权限 403、校验不通过 422、站端发布不能覆盖云端模板 409（且覆盖站端自己的模板仍为 200）。
- 后端全量测试；前端 `npm run build`，并重跑任务 5 Step 3 的 Node 验证脚本。


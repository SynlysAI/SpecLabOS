# API 接入设备的画布编排 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把"本地编排"替换为与 SmartAccess 一致的画布编排：API 接入设备在画布上拖节点、配参数，保存为带版本的工作流模板并从模板下发运行；按 SLS-PR-01 接入的新设备只加配置就能使用；工作流中心与任务中心的页面结构统一。

**Architecture:** 前端从 SmartAccess 画布里抽出通用画布内核，两种画布各自注册节点。后端新增与 `smartaccess_templates` 同构的 `workflow_templates` 集合和画布校验服务，新增 `standard_api` 适配器按 SLS-PR-01 调用设备，工作流引擎补上参数引用解析、内置等待和启动清理，统一的模板列表与任务详情由后端拼接。

**Tech Stack:** 后端 Python 3.12、FastAPI 0.115、Pydantic 2、MongoDB（pymongo，测试用 mongomock）、requests、jsonschema；前端 React 18、Vite 5、antd 5、React Flow（`@xyflow/react` 13）、axios。

**Spec:** `docs/superpowers/specs/2026-12-11-api-device-canvas-workflow-design.md`

## Global Constraints

- 分支是 `feature/device-canvas-workflow`（已从 `develop` 切出），不要在 `develop` 上直接提交。
- Python 命令一律走 conda 环境：`cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest -q`。改动前的基线是 165 passed。
- 前端只做构建检查：`cd E:/github_project/SpecLabOS/frontend && npm run build`。不写前端自动化测试，也不做浏览器走查。
- 不跑完整流程，不连真实设备。完整流程与验收由项目负责人负责。
- 函数注释用中文：功能说明加 `Args:`、`Returns:`，没有参数或返回值时只写功能说明。JS 和 JSX 沿用现有文件的 JSDoc 风格。
- 类里的方法顺序是 `__init__`、魔术方法、静态方法、类方法、公开方法、私有方法；用不到实例的函数写成 `@staticmethod`。
- 提交消息是中文标题加要点列表，不加任何 AI 署名，也不加 Co-Authored-By。
- 前端不新增 npm 依赖。后端只新增 `jsonschema==4.26.0`。
- SmartAccess 画布、模板、下发、站端发布与拉取的行为保持不变。
- 固定标识：画布格式 `device-canvas/v1`，内置等待动作键 `system.wait`，标准适配器类型 `standard_api`，模板集合 `workflow_templates`。
- 数值范围：等待时长不超过 86400 秒，轮询间隔不小于 1 秒，任务最长等待不超过 604800 秒。
- `tests/test_device_registry.py` 断言内置设备 12 台、能力 42 项、执行器 50 项。仓库里不要加入会被自动加载的标准设备定义，模板目录以 `_` 开头。

## Review Focus

以下是设计文档没有明说、但用户很可能遇到的情况。每一项都在负责该代码的任务里配了测试。

1. 模板保存后设备能力变了，用户直接点下发：期望被拦下并说明原因，而不是创建一个必然失败的任务。测试在 Task 11。
2. 参数引用的写法写错了，比如 `${step-1}` 少了字段名：期望保存时就被指出，而不是当成普通文本放过去。测试在 Task 10。
3. 设备返回的任务状态是小写，或者失败时没有带错误信息：期望步骤仍然判失败，并且有一条可读的原因。测试在 Task 4。
4. 第一个节点是等待节点：期望步骤仍然带着设备标识，运行能拿到设备锁。测试在 Task 10。
5. 服务重启时还有排队中的任务：期望只把运行中的标为失败，排队中的原样保留。测试在 Task 8。

## File Structure

后端：

| 文件 | 职责 | 动作 |
| --- | --- | --- |
| `backend/app/services/canvas_graph.py` | 两种画布共用的单链判定 | 新建 |
| `backend/app/services/smartaccess_canvas_service.py` | SmartAccess 画布服务，改为引用公共的单链判定 | 修改 |
| `backend/app/adapters/standard_api_client.py` | SLS-PR-01 接口客户端：拼地址、带认证、拆包络 | 新建 |
| `backend/app/adapters/standard_api_config.py` | 标准设备的配置登记与客户端构造 | 新建 |
| `backend/app/adapters/standard_capabilities.py` | 标准能力的通用声明 | 新建 |
| `backend/app/adapters/standard_api_adapter.py` | 标准接口设备适配器：下发、等待、控制、查询 | 新建 |
| `backend/app/adapters/adapter_service.py` | 适配器选择，登记标准适配器 | 修改 |
| `backend/app/adapters/local_adapter.py` | 不改 | — |
| `backend/app/devices/registry.py` | 注册表，补登记与注销函数 | 修改 |
| `backend/app/device_integrations/__init__.py` | 设备集成加载，识别标准接入 | 修改 |
| `backend/app/device_integrations/_standard_api_template/device.yaml` | 标准设备定义模板，不加载 | 新建 |
| `backend/mock_devices/standard_device.py` | 模拟标准设备 | 新建 |
| `backend/app/services/device_catalog_service.py` | 设备能力目录与版本计算 | 新建 |
| `backend/app/services/device_status_service.py` | 标准设备的设备状态读取 | 修改 |
| `backend/app/domain/step_params.py` | 步骤参数里的引用与运行时输入 | 新建 |
| `backend/app/domain/adapter.py` | 执行参数补步骤 ID | 修改 |
| `backend/app/domain/models.py` | 运行记录补模板字段 | 修改 |
| `backend/app/runners/workflow_runner.py` | 内置等待与参数引用解析 | 修改 |
| `backend/app/runners/workflow_dispatcher.py` | 把前序步骤结果传给运行器 | 修改 |
| `backend/app/repositories/workflow_repository.py` | 运行记录带模板字段，启动清理 | 修改 |
| `backend/app/services/workflow_service.py` | 基于模板创建运行 | 修改 |
| `backend/app/schemas/workflow_canvas.py` | 画布与模板的 Schema | 新建 |
| `backend/app/schemas/workflow.py` | 运行列表项补模板字段 | 修改 |
| `backend/app/repositories/workflow_template_repository.py` | 工作流模板仓储 | 新建 |
| `backend/app/repositories/event_repository.py` | 支持传入数据库 | 修改 |
| `backend/app/services/workflow_canvas_service.py` | 画布校验、转换与保存 | 新建 |
| `backend/app/services/template_identity.py` | 模板标识规则与版本递增 | 新建 |
| `backend/app/services/workflow_run_service.py` | 运行详情的事件与数据结果 | 新建 |
| `backend/app/api/routes/workflow_canvas.py` | 画布校验与保存接口 | 新建 |
| `backend/app/api/routes/workflow_templates.py` | 统一模板列表、详情与删除 | 新建 |
| `backend/app/api/routes/workflows.py` | 基于模板创建运行、运行详情扩展、数据绑定 | 修改 |
| `backend/app/api/routes/devices.py` | 设备能力目录接口 | 修改 |
| `backend/app/api/routes/smartaccess.py` | 运行列表补模板字段 | 修改 |
| `backend/app/services/smartaccess_service.py` | 运行列表补模板字段 | 修改 |
| `backend/app/api/app_factory.py` | 挂载新路由，启动时清理遗留运行 | 修改 |
| `backend/app/runtime.py` | 新服务的装配 | 修改 |
| `backend/requirements.txt` | 新增 jsonschema | 修改 |

前端：

| 文件 | 职责 | 动作 |
| --- | --- | --- |
| `frontend/src/components/canvasKit/*` | 通用画布内核：外壳、编辑器、节点卡片、节点库、保存弹窗、选设备窗口、单链规则、图标、样式 | 新建 |
| `frontend/src/components/smartaccessCanvas/*` | SmartAccess 专用：节点注册、锚点表单、截图预览、递增规则 | 修改，删除搬进内核的 7 个文件 |
| `frontend/src/components/deviceCanvas/*` | API 设备画布：节点注册、模型、表单、按参数定义渲染、Raman 专用表单 | 新建 |
| `frontend/src/pages/DeviceCanvasPage.jsx` | API 设备画布页 | 新建 |
| `frontend/src/pages/WorkflowTemplatesPage.jsx` | 统一的工作流模板列表 | 新建 |
| `frontend/src/pages/WorkflowRunsPage.jsx` | 统一的任务运行列表 | 重写 |
| `frontend/src/pages/WorkflowRunDetailPage.jsx` | 统一的运行详情 | 重写 |
| `frontend/src/pages/SmartAccessCanvasPage.jsx` | 改用内核，支持预选设备 | 重写 |
| `frontend/src/pages/TaskCenterPage.jsx` | 两个页签 | 重写 |
| `frontend/src/pages/WorkflowCenterPage.jsx`、`WorkflowBuilderPage.jsx`、`SmartAccessTemplatesPage.jsx`、`SmartAccessRunsPage.jsx` | 被统一页面取代 | 删除 |
| `frontend/src/components/WorkflowStepForm.jsx`、`WorkflowStepList.jsx` | 表单式编排的组件 | 删除 |
| `frontend/src/services/deviceCanvasApi.js`、`workflowTemplateApi.js` | 画布与模板接口 | 新建 |
| `frontend/src/services/workflowApi.js` | 补创建运行与数据绑定，去掉即编即跑 | 修改 |
| `frontend/src/router.jsx`、`layout/AppSidebar.jsx`、`layout/AppHeader.jsx` | 路由、菜单、说明文字 | 修改 |
| `README.md` | 画布编排与接口说明 | 修改 |

---

## 后端

### Task 1: 抽出共用的画布单链规则

把 `chain_order` 和 `CanvasChainError` 从 SmartAccess 画布服务里搬到公共模块，两种画布共用。

**Files:**
- Create: `backend/app/services/canvas_graph.py`
- Modify: `backend/app/services/smartaccess_canvas_service.py:1-27`（import 区）、`backend/app/services/smartaccess_canvas_service.py:52-135`（删除两个定义）
- Create: `backend/tests/test_canvas_graph.py`
- Modify: `backend/tests/test_smartaccess_canvas_service.py:1-11`（import 区）

**Interfaces:**
- Consumes: 无。
- Produces: `app.services.canvas_graph.CanvasChainError(node_id: str, message: str)`，属性 `.node_id`、`.message`；`app.services.canvas_graph.chain_order(graph) -> list[node]`，`graph` 只需要有 `.nodes` 和 `.edges`，节点需要有 `.id` 和 `.type`，边需要有 `.source` 和 `.target`；起止节点的 `type` 是 `start` 和 `end`。

- [ ] **Step 1: 写失败的测试**

创建 `backend/tests/test_canvas_graph.py`：

```python
"""共用画布单链规则测试。"""

from types import SimpleNamespace

import pytest

from app.services.canvas_graph import CanvasChainError, chain_order


def _node(node_id: str, node_type: str) -> SimpleNamespace:
    """构造只带单链判定所需字段的节点。"""
    return SimpleNamespace(id=node_id, type=node_type)


def _graph(nodes: list, edges: list) -> SimpleNamespace:
    """构造只带单链判定所需字段的画布。"""
    return SimpleNamespace(
        nodes=nodes,
        edges=[
            SimpleNamespace(source=source, target=target)
            for source, target in edges
        ],
    )


def test_chain_order_returns_action_nodes_between_start_and_end() -> None:
    """不依赖任何具体 Schema，也能按顺序返回起止之间的动作节点。"""
    graph = _graph(
        [_node("start", "start"), _node("a", "capability"), _node("b", "wait"), _node("end", "end")],
        [("start", "a"), ("a", "b"), ("b", "end")],
    )

    order = chain_order(graph)

    assert [node.id for node in order] == ["a", "b"]


def test_chain_order_rejects_fork() -> None:
    """动作节点有两条出线时判为不是单链。"""
    graph = _graph(
        [_node("start", "start"), _node("a", "capability"), _node("b", "capability"), _node("end", "end")],
        [("start", "a"), ("a", "b"), ("a", "end"), ("b", "end")],
    )

    with pytest.raises(CanvasChainError) as exc_info:
        chain_order(graph)

    assert exc_info.value.node_id == "a"


def test_chain_order_rejects_cycle() -> None:
    """链路成环时指出成环的节点。"""
    graph = _graph(
        [_node("start", "start"), _node("a", "capability"), _node("b", "capability"), _node("end", "end")],
        [("start", "a"), ("a", "b"), ("b", "a")],
    )

    with pytest.raises(CanvasChainError) as exc_info:
        chain_order(graph)

    assert "环" in exc_info.value.message
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_canvas_graph.py -q`
Expected: FAIL，错误是 `ModuleNotFoundError: No module named 'app.services.canvas_graph'`

- [ ] **Step 3: 新建公共模块**

创建 `backend/app/services/canvas_graph.py`：

```python
"""画布的单链规则：SmartAccess 画布与 API 设备画布共用。"""

from typing import Protocol


class CanvasNodeLike(Protocol):
    """单链判定所需的节点字段。"""

    id: str
    type: str


class CanvasGraphLike(Protocol):
    """单链判定所需的画布字段。"""

    nodes: list
    edges: list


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


def chain_order(graph: CanvasGraphLike) -> list[CanvasNodeLike]:
    """返回单链上的动作节点（不含起止节点）。

    Args:
        graph: 画布，只需要带 nodes 与 edges；节点带 id 与 type，边带 source 与 target。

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
    order: list[CanvasNodeLike] = []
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
```

- [ ] **Step 4: 让 SmartAccess 画布服务引用公共模块**

打开 `backend/app/services/smartaccess_canvas_service.py`，删除 `class CanvasChainError` 和 `def chain_order` 两个定义（当前是第 52 到 135 行，从 `class CanvasChainError(Exception):` 到 `return order`，连同两者之间和之后的空行）。

在 import 区，把 `from app.schemas.smartaccess_canvas import (` 这一段的上面加一行：

```python
from app.services.canvas_graph import CanvasChainError, chain_order  # noqa: F401
```

这一行同时用于对外转出：别的模块仍然可以从 `app.services.smartaccess_canvas_service` 导入这两个名字。

- [ ] **Step 5: 把现有测试的导入改到公共模块**

打开 `backend/tests/test_smartaccess_canvas_service.py`，把导入区里的这一段：

```python
from app.services.smartaccess_canvas_service import (
    CanvasChainError,
    chain_order,
    graph_to_workflow,
    next_version,
    validate_graph,
)
```

改成：

```python
from app.services.canvas_graph import CanvasChainError, chain_order
from app.services.smartaccess_canvas_service import (
    graph_to_workflow,
    next_version,
    validate_graph,
)
```

- [ ] **Step 6: 运行测试，确认通过**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_canvas_graph.py tests/test_smartaccess_canvas_service.py tests/test_smartaccess_routes.py -q`
Expected: 全部通过，没有 failed。

- [ ] **Step 7: 跑一遍全量测试**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest -q`
Expected: `168 passed`（原有 165 个加新增 3 个）。

- [ ] **Step 8: 提交**

```bash
cd E:/github_project/SpecLabOS && git add backend/app/services/canvas_graph.py backend/app/services/smartaccess_canvas_service.py backend/tests/test_canvas_graph.py backend/tests/test_smartaccess_canvas_service.py
git commit -m "抽出画布共用的单链规则" -m "- SmartAccess 画布与 API 设备画布共用同一段单链判定
- SmartAccess 画布的单链测试改为引用公共模块"
```

---

### Task 2: 标准设备接口客户端

按 SLS-PR-01 写一个只管"拼地址、带认证、拆包络"的客户端。后续的适配器、设备状态、能力目录都通过它调设备。

**Files:**
- Create: `backend/app/adapters/standard_api_client.py`
- Create: `backend/tests/test_standard_api_client.py`

**Interfaces:**
- Consumes: 无。
- Produces:
  - `StandardApiError(message: str, *, code: int = 0, http_status: int = 0)`，属性 `.message`、`.code`、`.http_status`。
  - `StandardApiConfig(base_url: str, token: str = "", auth_type: str = "bearer", timeout_seconds: float = 30.0)`，不可变的 dataclass。
  - `StandardApiClient(config: StandardApiConfig, requester=requests.request)`，`requester` 的签名同 `requests.request`。
  - `StandardApiClient` 的方法：`.config`（属性）、`.with_timeout(seconds) -> StandardApiClient`、`.get_device_info() -> dict`、`.get_device_status() -> dict`、`.create_task(payload: dict) -> dict`、`.get_task(task_id: str) -> dict`、`.task_action(action: str, task_id: str) -> dict`、`.get_task_results(task_id: str) -> dict`、`.get_task_files(task_id: str) -> dict`、`.request(method: str, path: str, *, json_body: dict | None = None) -> dict`。
  - `app.adapters.standard_api_client.API_PREFIX`，值为 `/api/v1`。

- [ ] **Step 1: 写失败的测试**

创建 `backend/tests/test_standard_api_client.py`：

```python
"""SLS-PR-01 标准设备接口客户端测试。"""

import pytest
import requests

from app.adapters.standard_api_client import (
    StandardApiClient,
    StandardApiConfig,
    StandardApiError,
)


class FakeResponse:
    """内存版 HTTP 响应。"""

    def __init__(self, payload: dict | None = None, status_code: int = 200) -> None:
        """初始化响应；payload 为 None 表示响应体不是 JSON。"""
        self._payload = payload
        self.status_code = status_code

    def json(self) -> dict:
        """返回预设的响应体。"""
        if self._payload is None:
            raise ValueError("响应不是 JSON")
        return self._payload


class RecordingRequester:
    """记录调用参数并返回预设响应的请求函数。"""

    def __init__(
        self,
        response: FakeResponse | None = None,
        error: Exception | None = None,
    ) -> None:
        """初始化请求函数。

        Args:
            response: 预设响应。
            error: 预设异常，不为 None 时调用即抛出。
        """
        self.calls: list[dict] = []
        self._response = response or FakeResponse(
            {"code": 0, "message": "ok", "data": {}}
        )
        self._error = error

    def __call__(self, **kwargs) -> FakeResponse:
        """记录参数后返回预设响应。"""
        self.calls.append(kwargs)
        if self._error is not None:
            raise self._error
        return self._response


def _client(requester: RecordingRequester, **config) -> StandardApiClient:
    """构造指向假地址的客户端。"""
    return StandardApiClient(
        StandardApiConfig(base_url="http://device.local", **config),
        requester=requester,
    )


def test_request_unwraps_data_and_sends_bearer_token() -> None:
    """拆出包络里的 data，并带上 Bearer 令牌。"""
    requester = RecordingRequester(
        FakeResponse({"code": 0, "message": "ok", "data": {"device_id": "d-1"}})
    )
    client = _client(requester, token="t-1")

    data = client.get_device_info()

    assert data == {"device_id": "d-1"}
    call = requester.calls[0]
    assert call["method"] == "GET"
    assert call["url"] == "http://device.local/api/v1/device/info"
    assert call["headers"]["Authorization"] == "Bearer t-1"
    assert call["timeout"] == 30.0


def test_api_key_auth_uses_header_and_keeps_existing_prefix() -> None:
    """API Key 走请求头；地址里已经有 /api/v1 时不重复拼接。"""
    requester = RecordingRequester()
    client = StandardApiClient(
        StandardApiConfig(
            base_url="http://device.local/api/v1/",
            token="k-1",
            auth_type="api_key",
        ),
        requester=requester,
    )

    client.get_device_status()

    call = requester.calls[0]
    assert call["url"] == "http://device.local/api/v1/device/status"
    assert call["headers"]["X-API-Key"] == "k-1"
    assert "Authorization" not in call["headers"]


def test_business_error_is_translated() -> None:
    """业务码非 0 时转成中文说明，并保留业务码。"""
    requester = RecordingRequester(
        FakeResponse(
            {"code": 41002, "message": "设备正在执行其他任务", "data": None},
            status_code=409,
        )
    )
    client = _client(requester)

    with pytest.raises(StandardApiError) as exc_info:
        client.create_task({"task_type": "t"})

    assert exc_info.value.code == 41002
    assert exc_info.value.message == "设备忙：设备正在执行其他任务"


def test_unknown_business_code_keeps_device_message() -> None:
    """表外的业务码原样保留设备返回的说明。"""
    requester = RecordingRequester(
        FakeResponse({"code": 50999, "message": "自定义错误", "data": None})
    )
    client = _client(requester)

    with pytest.raises(StandardApiError) as exc_info:
        client.get_task("T-1")

    assert exc_info.value.code == 50999
    assert exc_info.value.message == "设备返回错误：自定义错误"


@pytest.mark.parametrize(
    "error, fragment",
    [
        (requests.exceptions.Timeout("slow"), "设备响应超时"),
        (requests.exceptions.ConnectionError("down"), "设备连接失败"),
    ],
)
def test_network_errors_are_classified(error: Exception, fragment: str) -> None:
    """超时与连接失败分别给出可读的原因。"""
    client = _client(RecordingRequester(error=error))

    with pytest.raises(StandardApiError) as exc_info:
        client.get_task("T-1")

    assert fragment in exc_info.value.message


def test_auth_failure_is_reported_even_when_body_is_not_json() -> None:
    """HTTP 401 且响应体不是 JSON 时，仍然报认证失败。"""
    client = _client(RecordingRequester(FakeResponse(None, status_code=401)))

    with pytest.raises(StandardApiError) as exc_info:
        client.get_device_info()

    assert exc_info.value.code == 40101


def test_http_error_without_business_code_is_reported() -> None:
    """HTTP 500 且业务码为 0 时，按 HTTP 错误报告。"""
    requester = RecordingRequester(
        FakeResponse({"code": 0, "message": "ok", "data": {}}, status_code=500)
    )
    client = _client(requester)

    with pytest.raises(StandardApiError) as exc_info:
        client.get_device_info()

    assert exc_info.value.http_status == 500


def test_missing_data_returns_empty_dict() -> None:
    """设备没有返回 data 时返回空字典。"""
    client = _client(RecordingRequester(FakeResponse({"code": 0, "message": "ok"})))

    assert client.get_task_files("T-1") == {}


def test_with_timeout_returns_client_with_new_timeout() -> None:
    """with_timeout 只改超时，其余配置不变。"""
    requester = RecordingRequester()
    client = _client(requester, token="t-1")

    client.with_timeout(5).get_device_status()

    assert requester.calls[0]["timeout"] == 5
    assert requester.calls[0]["headers"]["Authorization"] == "Bearer t-1"


def test_task_action_posts_to_action_path() -> None:
    """任务控制拼出 /tasks/{id}/{action}。"""
    requester = RecordingRequester()
    client = _client(requester)

    client.task_action("stop", "T-1")

    call = requester.calls[0]
    assert call["method"] == "POST"
    assert call["url"] == "http://device.local/api/v1/tasks/T-1/stop"
    assert call["json"] == {}
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_standard_api_client.py -q`
Expected: FAIL，错误是 `ModuleNotFoundError: No module named 'app.adapters.standard_api_client'`

- [ ] **Step 3: 实现客户端**

创建 `backend/app/adapters/standard_api_client.py`：

```python
"""SLS-PR-01 标准设备接口客户端。"""

from dataclasses import dataclass, replace
from typing import Any, Callable

import requests

API_PREFIX = "/api/v1"

BUSINESS_CODE_MESSAGES: dict[int, str] = {
    40001: "参数校验失败",
    40101: "设备认证失败",
    40301: "无权限调用设备接口",
    40401: "设备侧资源不存在",
    40901: "设备任务状态冲突",
    41001: "设备不支持该能力",
    41002: "设备忙",
    42001: "设备硬件或工艺异常",
    50001: "设备内部错误",
}


class StandardApiError(Exception):
    """标准设备调用失败。"""

    def __init__(
        self,
        message: str,
        *,
        code: int = 0,
        http_status: int = 0,
    ) -> None:
        """初始化调用错误。

        Args:
            message: 面向用户的中文说明。
            code: 设备返回的业务码；网络错误或非业务错误时为 0。
            http_status: 设备返回的 HTTP 状态码；没有响应时为 0。
        """
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status


@dataclass(frozen=True)
class StandardApiConfig:
    """单台标准设备的连接配置。"""

    base_url: str
    token: str = ""
    auth_type: str = "bearer"
    timeout_seconds: float = 30.0


Requester = Callable[..., Any]


class StandardApiClient:
    """SLS-PR-01 标准设备接口客户端。

    只负责拼地址、带认证、拆统一包络，不关心业务语义。
    """

    def __init__(
        self,
        config: StandardApiConfig,
        requester: Requester = requests.request,
    ) -> None:
        """初始化客户端。

        Args:
            config: 连接配置。
            requester: 发起 HTTP 请求的函数，签名同 requests.request；测试时可替换。
        """
        self._config = config
        self._requester = requester

    @property
    def config(self) -> StandardApiConfig:
        """连接配置。"""
        return self._config

    def with_timeout(self, timeout_seconds: float) -> "StandardApiClient":
        """返回一个只改了超时时间的新客户端。

        Args:
            timeout_seconds: 单次调用的超时时间（秒）。

        Returns:
            超时时间不同的新客户端。
        """
        return StandardApiClient(
            replace(self._config, timeout_seconds=timeout_seconds),
            self._requester,
        )

    def get_device_info(self) -> dict:
        """读取设备信息，对应 GET /device/info。"""
        return self.request("GET", "/device/info")

    def get_device_status(self) -> dict:
        """读取设备状态，对应 GET /device/status。"""
        return self.request("GET", "/device/status")

    def create_task(self, payload: dict) -> dict:
        """下发任务，对应 POST /tasks。"""
        return self.request("POST", "/tasks", json_body=payload)

    def get_task(self, task_id: str) -> dict:
        """查询任务，对应 GET /tasks/{task_id}。"""
        return self.request("GET", f"/tasks/{task_id}")

    def task_action(self, action: str, task_id: str) -> dict:
        """控制任务，对应 POST /tasks/{task_id}/{action}。"""
        return self.request("POST", f"/tasks/{task_id}/{action}", json_body={})

    def get_task_results(self, task_id: str) -> dict:
        """读取任务结果，对应 GET /tasks/{task_id}/results。"""
        return self.request("GET", f"/tasks/{task_id}/results")

    def get_task_files(self, task_id: str) -> dict:
        """读取任务文件清单，对应 GET /tasks/{task_id}/files。"""
        return self.request("GET", f"/tasks/{task_id}/files")

    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict | None = None,
    ) -> dict:
        """调用设备接口并返回统一包络里的 data。

        Args:
            method: HTTP 方法。
            path: 相对基础路径的接口路径，如 /tasks。
            json_body: 请求体；没有请求体时为 None。

        Returns:
            包络里的 data；设备没有返回 data 时为空字典。

        Raises:
            StandardApiError: 网络异常、认证失败、HTTP 错误或业务码非 0。
        """
        url = self._build_url(self._config.base_url, path)
        try:
            response = self._requester(
                method=method,
                url=url,
                json=json_body,
                headers=self._build_headers(),
                timeout=self._config.timeout_seconds,
            )
        except requests.exceptions.Timeout as exc:
            raise StandardApiError(f"设备响应超时：{path}") from exc
        except requests.exceptions.ConnectionError as exc:
            raise StandardApiError(f"设备连接失败：{path}") from exc
        except requests.exceptions.RequestException as exc:
            raise StandardApiError(f"设备请求失败：{exc}") from exc
        return self._unwrap(response, path)

    @staticmethod
    def _build_url(base_url: str, path: str) -> str:
        """拼出完整的接口地址。

        基础地址带不带 /api/v1 都可以，带了的不会重复拼接。

        Args:
            base_url: 设备侧服务的基础地址。
            path: 相对基础路径的接口路径。

        Returns:
            完整地址。
        """
        root = str(base_url or "").rstrip("/")
        if not root.endswith(API_PREFIX):
            root = f"{root}{API_PREFIX}"
        return f"{root}/{str(path).lstrip('/')}"

    def _build_headers(self) -> dict:
        """构造请求头，按认证方式带上令牌。"""
        headers = {"Accept": "application/json"}
        if self._config.token:
            if self._config.auth_type == "api_key":
                headers["X-API-Key"] = self._config.token
            else:
                headers["Authorization"] = f"Bearer {self._config.token}"
        return headers

    @staticmethod
    def _unwrap(response: Any, path: str) -> dict:
        """拆统一包络。

        Args:
            response: HTTP 响应。
            path: 本次调用的接口路径，用于错误说明。

        Returns:
            包络里的 data。

        Raises:
            StandardApiError: 认证失败、HTTP 错误或业务码非 0。
        """
        http_status = int(getattr(response, "status_code", 0) or 0)
        if http_status in (401, 403):
            raise StandardApiError(
                "设备认证失败或无权限，请检查设备令牌",
                code=40101,
                http_status=http_status,
            )
        try:
            body = response.json()
        except ValueError as exc:
            raise StandardApiError(
                f"设备响应不是 JSON（HTTP {http_status}）：{path}",
                http_status=http_status,
            ) from exc
        if not isinstance(body, dict):
            raise StandardApiError(
                f"设备响应格式不正确：{path}",
                http_status=http_status,
            )
        code = int(body.get("code") or 0)
        message = str(body.get("message") or "").strip()
        if code != 0:
            label = BUSINESS_CODE_MESSAGES.get(code, "设备返回错误")
            raise StandardApiError(
                f"{label}：{message}" if message else label,
                code=code,
                http_status=http_status,
            )
        if http_status >= 400:
            raise StandardApiError(
                f"设备接口 HTTP 错误 {http_status}：{path}",
                http_status=http_status,
            )
        data = body.get("data")
        return dict(data) if isinstance(data, dict) else {}
```

- [ ] **Step 4: 运行测试，确认通过**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_standard_api_client.py -q`
Expected: `11 passed`

- [ ] **Step 5: 提交**

```bash
cd E:/github_project/SpecLabOS && git add backend/app/adapters/standard_api_client.py backend/tests/test_standard_api_client.py
git commit -m "新增 SLS-PR-01 标准设备接口客户端" -m "- 拼地址、带认证、拆统一包络，业务码转成中文说明
- 超时与连接失败分别归类，请求函数可替换便于测试"
```

---

### Task 3: 标准接入的配置登记与能力登记

让平台认识"标准接口设备"：加载 `adapter_type: standard_api` 的 `device.yaml`，登记设备和一组标准能力，并能构造出客户端。做完这个任务，"新设备只加配置"的底座就有了。

**Files:**
- Create: `backend/app/adapters/standard_api_config.py`
- Create: `backend/app/adapters/standard_capabilities.py`
- Modify: `backend/app/devices/registry.py`（在 `register_device` 之后和 `register_local_executor` 之后各加函数）
- Modify: `backend/app/device_integrations/__init__.py`（import 区与 `_load_integration_config`）
- Create: `backend/app/device_integrations/_standard_api_template/device.yaml`
- Create: `backend/tests/test_standard_api_config.py`

**Interfaces:**
- Consumes: Task 2 的 `StandardApiClient`、`StandardApiConfig`、`StandardApiError`。
- Produces:
  - `app.adapters.standard_api_config.STANDARD_ADAPTER_TYPE`（`"standard_api"`）、`STANDARD_ACTIONS`（9 个动作名的元组）、`StandardDeviceSpec(device_id, vendor, category, auth_type="bearer", timeout_seconds=30.0)`。
  - `register_standard_device(spec)`、`unregister_standard_device(device_id)`、`get_standard_device_spec(device_id) -> StandardDeviceSpec | None`、`is_standard_device(device_id) -> bool`、`action_suffix(capability_key) -> str`（取能力键最后一段）。
  - `build_standard_client(device_id: str, requester=None) -> StandardApiClient`：从 `get_settings().devices.items[device_id].endpoints` 读 `base_url` 和 `auth_token_env`，令牌取自环境变量；配置缺失时抛 `StandardApiError`。
  - `app.adapters.standard_capabilities.standard_capability_definitions(vendor: str, category: str) -> list[DeviceCapability]`。
  - `app.devices.registry.register_capability(capability)`、`unregister_device(device_id)`、`unregister_capability(capability_key)`。

- [ ] **Step 1: 写失败的测试**

创建 `backend/tests/test_standard_api_config.py`：

```python
"""标准接入的配置登记与能力登记测试。"""

from pathlib import Path
from types import SimpleNamespace

from app.adapters.standard_api_client import StandardApiError
from app.adapters.standard_api_config import (
    STANDARD_ACTIONS,
    build_standard_client,
    get_standard_device_spec,
    unregister_standard_device,
)
from app.core.config import get_settings
from app.device_integrations import _load_integration_config
from app.devices.registry import (
    get_capability,
    get_device,
    unregister_capability,
    unregister_device,
)

DEVICE_ID = "通用-演示实验室-示例光谱仪-01"


class RecordingRequester:
    """记录调用参数的请求函数，返回空包络。"""

    def __init__(self) -> None:
        """初始化调用记录。"""
        self.calls: list[dict] = []

    def __call__(self, **kwargs) -> SimpleNamespace:
        """记录参数后返回一个 200 的空包络。"""
        self.calls.append(kwargs)
        return SimpleNamespace(
            status_code=200,
            json=lambda: {"code": 0, "message": "ok", "data": {}},
        )
VENDOR = "demo"

DEVICE_YAML = """\
device_type: DemoSpectrometer
category: 光谱仪
adapter_type: standard_api
vendor: demo

instances:
  通用-演示实验室-示例光谱仪-01:
    name: 示例光谱仪-01
    location: A-101
    enabled: true
    auth_type: api_key
    timeout_seconds: 12
    endpoints:
      base_url: http://127.0.0.1:8021
      auth_token_env: DEMO_DEVICE_TOKEN
"""


def _load(tmp_path: Path, content: str = DEVICE_YAML) -> None:
    """把设备定义写进临时目录并加载。"""
    integration_dir = tmp_path / "demo_spectrometer"
    integration_dir.mkdir()
    (integration_dir / "device.yaml").write_text(content, encoding="utf-8")
    _load_integration_config(integration_dir)


def _cleanup() -> None:
    """清掉本测试登记的设备、能力和配置，不影响其他测试。"""
    unregister_device(DEVICE_ID)
    for action in STANDARD_ACTIONS:
        unregister_capability(f"{VENDOR}.{action}")
    unregister_standard_device(DEVICE_ID)
    get_settings().devices.items.pop(DEVICE_ID, None)


def test_standard_integration_registers_device_capabilities_and_client(
    tmp_path,
    monkeypatch,
) -> None:
    """加载标准设备定义后，设备、能力、配置和客户端都能拿到。"""
    monkeypatch.setenv("DEMO_DEVICE_TOKEN", "secret-token")
    try:
        _load(tmp_path)

        device = get_device(DEVICE_ID)
        assert device is not None
        assert device.adapter_type == "standard_api"
        assert device.device_type == "DemoSpectrometer"
        assert device.name == "示例光谱仪-01"

        capability = get_capability("demo.task_create")
        assert capability is not None
        assert capability.device_category == "光谱仪"
        assert "task_type" in capability.parameter_schema.get("required", [])
        assert get_capability("demo.device_status") is not None

        spec = get_standard_device_spec(DEVICE_ID)
        assert spec is not None
        assert spec.vendor == VENDOR
        assert spec.auth_type == "api_key"
        assert spec.timeout_seconds == 12.0

        client = build_standard_client(DEVICE_ID)
        assert client.config.base_url == "http://127.0.0.1:8021"
        assert client.config.token == "secret-token"
        assert client.config.auth_type == "api_key"
        assert client.config.timeout_seconds == 12.0
    finally:
        _cleanup()


def test_standard_client_url_is_not_duplicated_when_base_url_has_prefix(
    tmp_path,
    monkeypatch,
) -> None:
    """真实地址放在实例配置里且已带 /api/v1 时，不会拼出两段前缀。"""
    monkeypatch.setenv("DEMO_DEVICE_TOKEN", "secret-token")
    requester = RecordingRequester()
    try:
        _load(tmp_path)
        get_settings().devices.items[DEVICE_ID].endpoints["base_url"] = (
            "http://device.local/api/v1"
        )

        build_standard_client(DEVICE_ID, requester=requester).get_device_info()

        assert requester.calls[0]["url"] == "http://device.local/api/v1/device/info"
    finally:
        _cleanup()


def test_missing_token_env_yields_empty_token(tmp_path, monkeypatch) -> None:
    """环境变量没有配置时令牌为空，由设备侧拒绝。"""
    monkeypatch.delenv("DEMO_DEVICE_TOKEN", raising=False)
    try:
        _load(tmp_path)

        client = build_standard_client(DEVICE_ID)

        assert client.config.token == ""
    finally:
        _cleanup()


def test_build_client_rejects_non_standard_device() -> None:
    """不是标准接口设备的，不给构造客户端。"""
    try:
        build_standard_client("nmr_2278")
    except StandardApiError as exc:
        assert "不是标准接口设备" in exc.message
    else:
        raise AssertionError("应当抛出 StandardApiError")


def test_build_client_requires_base_url(tmp_path) -> None:
    """没有配接口地址时给出明确的原因。"""
    try:
        _load(tmp_path)
        get_settings().devices.items[DEVICE_ID].endpoints.pop("base_url", None)

        build_standard_client(DEVICE_ID)
    except StandardApiError as exc:
        assert "base_url" in exc.message
    finally:
        _cleanup()


def test_builtin_registry_counts_are_untouched_by_template_directory() -> None:
    """仓库里的标准设备模板目录以下划线开头，不会被自动加载。"""
    from app.device_integrations import _iter_integration_dirs

    names = [path.name for path in _iter_integration_dirs()]

    assert "_standard_api_template" not in names
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_standard_api_config.py -q`
Expected: FAIL，错误是 `ModuleNotFoundError: No module named 'app.adapters.standard_api_config'`

- [ ] **Step 3: 新建配置登记模块**

创建 `backend/app/adapters/standard_api_config.py`：

```python
"""标准接入设备的配置登记与客户端构造。"""

import os
from dataclasses import dataclass

from app.adapters.standard_api_client import StandardApiClient, StandardApiError
from app.core.config import get_settings

STANDARD_ADAPTER_TYPE = "standard_api"
DEFAULT_TIMEOUT_SECONDS = 30.0

STANDARD_ACTIONS: tuple[str, ...] = (
    "task_create",
    "task_start",
    "task_pause",
    "task_resume",
    "task_stop",
    "task_status",
    "task_results",
    "task_files",
    "device_status",
)


@dataclass(frozen=True)
class StandardDeviceSpec:
    """标准接口设备的接入信息。"""

    device_id: str
    vendor: str
    category: str
    auth_type: str = "bearer"
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS


_STANDARD_DEVICES: dict[str, StandardDeviceSpec] = {}


def register_standard_device(spec: StandardDeviceSpec) -> None:
    """登记一台标准接口设备。

    Args:
        spec: 接入信息。
    """
    _STANDARD_DEVICES[spec.device_id] = spec


def unregister_standard_device(device_id: str) -> None:
    """注销一台标准接口设备，测试清理用。

    Args:
        device_id: 设备标识。
    """
    _STANDARD_DEVICES.pop(device_id, None)


def get_standard_device_spec(device_id: str) -> StandardDeviceSpec | None:
    """读取标准接口设备的接入信息。

    Args:
        device_id: 设备标识。

    Returns:
        接入信息；没有登记时为 None。
    """
    return _STANDARD_DEVICES.get(device_id)


def is_standard_device(device_id: str) -> bool:
    """判断设备是否按标准接口接入。

    Args:
        device_id: 设备标识。

    Returns:
        是标准接口设备时为 True。
    """
    return device_id in _STANDARD_DEVICES


def action_suffix(capability_key: str) -> str:
    """取能力键的最后一段，即标准动作名。

    Args:
        capability_key: 能力键，形如 demo.task_create。

    Returns:
        标准动作名，如 task_create。
    """
    return capability_key.rsplit(".", 1)[-1]


def build_standard_client(
    device_id: str,
    requester=None,
) -> StandardApiClient:
    """为标准接口设备构造接口客户端。

    地址取设备实例配置的 endpoints.base_url，令牌取 endpoints.auth_token_env
    指向的环境变量。实例配置可以在不入库的 config/devices.yaml 里覆盖。

    Args:
        device_id: 设备标识。
        requester: 替换默认 HTTP 请求函数，测试用。

    Returns:
        接口客户端。

    Raises:
        StandardApiError: 设备不是标准接口设备，或者没有配置接口地址。
    """
    spec = get_standard_device_spec(device_id)
    if spec is None:
        raise StandardApiError(f"设备 {device_id} 不是标准接口设备")
    item = get_settings().devices.items.get(device_id)
    endpoints = dict(getattr(item, "endpoints", None) or {})
    base_url = str(endpoints.get("base_url") or "").strip()
    if not base_url:
        raise StandardApiError(f"设备 {device_id} 未配置接口地址 base_url")
    token = ""
    token_env = str(endpoints.get("auth_token_env") or "").strip()
    if token_env:
        token = os.environ.get(token_env, "")
    config = StandardApiConfig(
        base_url=base_url,
        token=token,
        auth_type=spec.auth_type,
        timeout_seconds=spec.timeout_seconds,
    )
    if requester is not None:
        return StandardApiClient(config, requester=requester)
    return StandardApiClient(config)
```

- [ ] **Step 4: 新建标准能力的通用声明**

创建 `backend/app/adapters/standard_capabilities.py`：

```python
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
```

- [ ] **Step 5: 给注册表补登记与注销函数**

打开 `backend/app/devices/registry.py`。在 `register_device` 函数之后（`def capability(device_category: str):` 之前）加入：

```python
def unregister_device(device_id: str) -> None:
    """注销设备资源，测试清理用。

    Args:
        device_id: 设备标识。
    """
    _DEVICE_REGISTRY.pop(device_id, None)


def register_capability(capability: DeviceCapability) -> None:
    """登记一条能力声明。

    装饰器 @capability 适合写在设备模块里；按配置加载的设备拿到的是现成的能力对象，
    用这个函数登记。

    Args:
        capability: 能力声明。
    """
    _CAPABILITY_REGISTRY[capability.capability_key] = capability


def unregister_capability(capability_key: str) -> None:
    """注销能力声明，测试清理用。

    Args:
        capability_key: 能力标识。
    """
    _CAPABILITY_REGISTRY.pop(capability_key, None)
```

- [ ] **Step 6: 让设备集成加载识别标准接入**

打开 `backend/app/device_integrations/__init__.py`。把文件开头到 `_INTEGRATION_ROOT` 那一行为止的 import 区改成：

```python
"""设备集成插件扫描入口。"""

import importlib.util
import logging
from pathlib import Path
from types import ModuleType
from typing import Any

import yaml

from app.adapters.standard_api_config import (
    DEFAULT_TIMEOUT_SECONDS,
    STANDARD_ADAPTER_TYPE,
    StandardDeviceSpec,
    register_standard_device,
)
from app.adapters.standard_capabilities import standard_capability_definitions
from app.core.config import DeviceItemSettings, get_settings
from app.devices.registry import register_capability, register_device
from app.domain.device import DeviceResource

logger = logging.getLogger(__name__)

_INTEGRATION_ROOT = Path(__file__).resolve().parent
```

相对原来只多了三处：`import logging`、`register_capability`，以及标准接入相关的四个名字和 `standard_capability_definitions`。

把 `_load_integration_config` 整个函数替换成：

```python
def _load_integration_config(integration_dir: Path) -> None:
    """加载单个集成目录中的设备定义。

    adapter_type 为 standard_api 的目录按标准接入处理：登记设备与接入信息，
    并按 vendor 自动登记一组标准能力，不需要 capabilities.py。

    Args:
        integration_dir: 设备集成目录。
    """
    config_file = integration_dir / "device.yaml"
    if not config_file.is_file():
        return
    raw_config = yaml.safe_load(config_file.read_text(encoding="utf-8"))
    if not isinstance(raw_config, dict):
        return

    device_type = str(raw_config.get("device_type") or "")
    category = str(raw_config.get("category") or "")
    adapter_type = raw_config.get("adapter_type")
    capabilities = raw_config.get("capabilities") or []
    instances = raw_config.get("instances") or {}
    if not isinstance(instances, dict):
        return

    is_standard = adapter_type == STANDARD_ADAPTER_TYPE
    vendor = str(raw_config.get("vendor") or "").strip()
    if is_standard and (not vendor or not category):
        logger.warning(
            "标准接入设备定义 %s 缺少 vendor 或 category，已跳过",
            config_file,
        )
        return

    for device_id, instance_config in instances.items():
        if not isinstance(instance_config, dict):
            continue
        register_device(_build_device_resource(
            str(device_id),
            instance_config,
            device_type,
            category,
            adapter_type,
            capabilities,
        ))
        _register_instance_settings(str(device_id), instance_config)
        if is_standard:
            register_standard_device(StandardDeviceSpec(
                device_id=str(device_id),
                vendor=vendor,
                category=str(instance_config.get("category") or category),
                auth_type=str(instance_config.get("auth_type") or "bearer"),
                timeout_seconds=float(
                    instance_config.get("timeout_seconds") or DEFAULT_TIMEOUT_SECONDS
                ),
            ))

    if is_standard:
        for capability in standard_capability_definitions(vendor, category):
            register_capability(capability)
```

- [ ] **Step 7: 放一份不会被加载的模板**

创建 `backend/app/device_integrations/_standard_api_template/device.yaml`：

```yaml
# 标准接口设备定义模板：给按 SLS-PR-01 接入的设备复制使用。
# 本目录以下划线开头，平台不会加载；复制为 device_integrations/<设备目录>/ 后才生效。
# 不需要 capabilities.py，平台会按 vendor 自动登记标准能力。

device_type: DemoSpectrometer           # 设备类型标识，PascalCase
category: 光谱仪                         # 设备分类
adapter_type: standard_api               # 按标准接口执行，不写设备模块
vendor: demo                             # 能力键前缀，能力键形如 demo.task_create

instances:
  通用-演示实验室-示例光谱仪-01:
    name: 示例光谱仪-01
    location: A-101
    enabled: true
    auth_type: bearer                    # bearer（默认）或 api_key
    timeout_seconds: 30                  # 单次调用超时（秒）
    endpoints:
      base_url: http://<device-host>     # 设备侧服务地址，带不带 /api/v1 都可以
      auth_token_env: DEMO_DEVICE_TOKEN  # 存放 Token 的环境变量名，Token 不写进仓库
    status_timeout_seconds: 5            # 设备状态查询超时（秒）
```

- [ ] **Step 8: 运行测试，确认通过**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_standard_api_config.py tests/test_device_registry.py -q`
Expected: 全部通过。`test_device_registry.py` 里的数量断言仍是 12、42、50。

- [ ] **Step 9: 跑一遍全量测试**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest -q`
Expected: `185 passed`（179 加新增 6 个）。

- [ ] **Step 10: 提交**

```bash
cd E:/github_project/SpecLabOS && git add backend/app/adapters/standard_api_config.py backend/app/adapters/standard_capabilities.py backend/app/devices/registry.py backend/app/device_integrations/__init__.py backend/app/device_integrations/_standard_api_template/device.yaml backend/tests/test_standard_api_config.py
git commit -m "设备集成支持按标准接口配置接入" -m "- adapter_type 为 standard_api 的设备定义自动登记设备与一组标准能力，不需要写设备模块
- 接口地址取设备实例配置，令牌取环境变量
- 附一份不会被加载的标准设备定义模板"
```

---
### Task 4: 标准接口设备适配器

`adapter_type` 为 `standard_api` 的设备都走这个适配器：按能力键最后一段分发到设备接口。"下发任务"在这里负责等任务完成。

**Files:**
- Modify: `backend/app/domain/adapter.py`（`ExecutionParams` 加 `step_id`）
- Create: `backend/app/adapters/standard_api_adapter.py`
- Modify: `backend/app/adapters/adapter_service.py:5`（登记适配器）
- Create: `backend/tests/test_standard_api_adapter.py`

**Interfaces:**
- Consumes: Task 2 的 `StandardApiClient`、`StandardApiError`；Task 3 的 `STANDARD_ACTIONS`、`action_suffix`、`build_standard_client`。
- Produces:
  - `ExecutionParams` 多一个字段 `step_id: str = ""`。
  - `StandardApiAdapter(client_factory=None)`，`client_factory(device_id) -> StandardApiClient`，默认是 `build_standard_client`。
  - `wait_for_task(client, task_id, *, poll_interval_seconds, timeout_seconds, stop_on_timeout) -> dict`，超时抛 `StandardApiError`。
  - "下发任务"成功时返回的 data：`{"task_id", "status", "progress", "result"?}`；不等待时返回 `{"task_id", "status", "task"}`。
  - 模块级 `_sleep`、`_clock` 两个名字，默认是 `time.sleep`、`time.monotonic`，测试时替换。

- [ ] **Step 1: 写失败的测试**

创建 `backend/tests/test_standard_api_adapter.py`：

```python
"""标准接口设备适配器测试。"""

import asyncio

import pytest

from app.adapters import standard_api_adapter
from app.adapters.standard_api_adapter import StandardApiAdapter, wait_for_task
from app.adapters.standard_api_client import StandardApiError
from app.domain.adapter import ExecutionParams


class FakeClient:
    """内存版标准设备客户端，记录调用并返回预设数据。"""

    def __init__(self, tasks: dict[str, dict] | None = None) -> None:
        """初始化客户端。

        Args:
            tasks: 设备侧已有的任务，键是任务 ID。
        """
        self.tasks: dict[str, dict] = tasks or {}
        self.created: list[dict] = []
        self.calls: list[tuple[str, str]] = []
        self.results: dict = {
            "task_id": "T-1",
            "status": "COMPLETED",
            "metrics": [],
            "data": {"ok": True},
            "file_ids": [],
        }
        self.status: dict = {"device_id": "std-1", "status": "IDLE"}
        self.create_error: StandardApiError | None = None

    def create_task(self, payload: dict) -> dict:
        """记录下发的任务并返回设备侧任务对象。"""
        self.created.append(payload)
        if self.create_error is not None:
            raise self.create_error
        task = self.tasks.get("T-1") or {"task_id": "T-1", "status": "RUNNING"}
        self.tasks.setdefault("T-1", dict(task))
        return dict(self.tasks["T-1"])

    def get_task(self, task_id: str) -> dict:
        """返回任务对象。"""
        self.calls.append(("get_task", task_id))
        return dict(self.tasks[task_id])

    def task_action(self, action: str, task_id: str) -> dict:
        """记录控制动作并返回任务对象。"""
        self.calls.append((action, task_id))
        return dict(self.tasks[task_id])

    def get_task_results(self, task_id: str) -> dict:
        """返回任务结果。"""
        self.calls.append(("get_task_results", task_id))
        return dict(self.results)

    def get_task_files(self, task_id: str) -> dict:
        """返回空的文件清单。"""
        self.calls.append(("get_task_files", task_id))
        return {"items": [], "page": 1, "page_size": 20, "total": 0}

    def get_device_status(self) -> dict:
        """返回设备状态。"""
        self.calls.append(("get_device_status", ""))
        return dict(self.status)


def _params(config: dict, capability_key: str = "std.task_create") -> ExecutionParams:
    """构造带步骤 ID 的执行参数。"""
    return ExecutionParams(
        run_id="run-1",
        device_id="std-1",
        capability_key=capability_key,
        config=config,
        step_id="step-1",
    )


def _execute(
    client: FakeClient,
    config: dict,
    capability_key: str = "std.task_create",
):
    """用假客户端同步执行一次能力调用。"""
    adapter = StandardApiAdapter(client_factory=lambda device_id: client)
    return asyncio.run(adapter.execute(_params(config, capability_key)))


def test_create_task_waits_until_done_and_returns_result() -> None:
    """下发后等到任务完成，结果里带上设备返回的任务结果；小写的状态也能识别。"""
    client = FakeClient(
        {"T-1": {"task_id": "T-1", "status": "completed", "progress": 100, "result_ready": True}}
    )

    result = _execute(client, {"task_type": "acquire", "params": {"sample_name": "S-1"}})

    assert result.success is True
    assert result.data["task_id"] == "T-1"
    assert result.data["status"] == "COMPLETED"
    assert result.data["progress"] == 100
    assert result.data["result"]["data"] == {"ok": True}
    assert client.created[0]["client_task_id"] == "run-1:step-1"
    assert client.created[0]["task_type"] == "acquire"
    assert client.created[0]["params"] == {"sample_name": "S-1"}
    assert client.created[0]["auto_start"] is True
    assert "method_id" not in client.created[0]


def test_create_task_without_wait_returns_created_task() -> None:
    """关闭等待时只创建任务，不查询状态。"""
    client = FakeClient()

    result = _execute(
        client,
        {
            "task_type": "acquire",
            "params": {},
            "wait_until_done": False,
            "method_id": "m-1",
            "remark": "样品 3",
        },
    )

    assert result.success is True
    assert result.data["status"] == "RUNNING"
    assert result.data["task"]["task_id"] == "T-1"
    assert client.calls == []
    assert client.created[0]["method_id"] == "m-1"
    assert client.created[0]["remark"] == "样品 3"


def test_failed_task_fails_step_with_device_message() -> None:
    """任务失败时步骤失败，原因取设备返回的信息。"""
    client = FakeClient(
        {
            "T-1": {
                "task_id": "T-1",
                "status": "FAILED",
                "error": {"code": "E-TEMP", "message": "探头温度超限"},
            }
        }
    )

    result = _execute(client, {"task_type": "acquire"})

    assert result.success is False
    assert result.error == "设备任务失败：探头温度超限"


def test_failed_task_without_error_still_reports_reason() -> None:
    """任务失败但设备没有带错误信息时，仍然有一条可读的原因。"""
    client = FakeClient({"T-1": {"task_id": "T-1", "status": "FAILED", "error": None}})

    result = _execute(client, {"task_type": "acquire"})

    assert result.success is False
    assert result.error == "设备任务失败：FAILED"


def test_canceled_task_fails_step() -> None:
    """任务被取消时步骤失败。"""
    client = FakeClient(
        {
            "T-1": {
                "task_id": "T-1",
                "status": "CANCELED",
                "error": {"code": None, "message": "操作员停止"},
            }
        }
    )

    result = _execute(client, {"task_type": "acquire"})

    assert result.success is False
    assert result.error == "设备任务被取消：操作员停止"


def _freeze_clock(monkeypatch) -> dict:
    """把适配器里的时钟和睡眠换成不等待的假实现。"""
    now = {"value": 0.0}

    def fake_sleep(seconds: float) -> None:
        now["value"] += seconds

    monkeypatch.setattr(standard_api_adapter, "_clock", lambda: now["value"])
    monkeypatch.setattr(standard_api_adapter, "_sleep", fake_sleep)
    return now


def test_wait_timeout_stops_device_task(monkeypatch) -> None:
    """等待超时后停止设备上的任务，并报告超时。"""
    _freeze_clock(monkeypatch)
    client = FakeClient({"T-1": {"task_id": "T-1", "status": "RUNNING"}})

    with pytest.raises(StandardApiError) as exc_info:
        wait_for_task(
            client,
            "T-1",
            poll_interval_seconds=5,
            timeout_seconds=20,
            stop_on_timeout=True,
        )

    assert "超时" in exc_info.value.message
    assert ("stop", "T-1") in client.calls


def test_wait_timeout_keeps_task_when_stop_disabled(monkeypatch) -> None:
    """关闭"超时后停止"时不去动设备上的任务。"""
    _freeze_clock(monkeypatch)
    client = FakeClient({"T-1": {"task_id": "T-1", "status": "RUNNING"}})

    with pytest.raises(StandardApiError):
        wait_for_task(
            client,
            "T-1",
            poll_interval_seconds=5,
            timeout_seconds=20,
            stop_on_timeout=False,
        )

    assert ("stop", "T-1") not in client.calls


def test_device_business_error_fails_step() -> None:
    """设备返回业务错误时步骤失败，原因照搬。"""
    client = FakeClient()
    client.create_error = StandardApiError("设备忙：正在执行其他任务", code=41002)

    result = _execute(client, {"task_type": "acquire"})

    assert result.success is False
    assert result.error == "设备忙：正在执行其他任务"


def test_task_action_invokes_device_control() -> None:
    """停止任务走设备的任务控制接口。"""
    client = FakeClient({"T-9": {"task_id": "T-9", "status": "RUNNING"}})

    result = _execute(client, {"task_id": "T-9"}, "std.task_stop")

    assert result.success is True
    assert client.calls == [("stop", "T-9")]


def test_query_actions_call_device() -> None:
    """查询状态、文件清单和设备状态分别调对应接口。"""
    client = FakeClient({"T-9": {"task_id": "T-9", "status": "RUNNING"}})

    status = _execute(client, {"task_id": "T-9"}, "std.task_status")
    files = _execute(client, {"task_id": "T-9"}, "std.task_files")
    device = _execute(client, {}, "std.device_status")

    assert status.data["task_id"] == "T-9"
    assert files.data["total"] == 0
    assert device.data["status"] == "IDLE"


def test_missing_task_id_is_reported() -> None:
    """控制与查询类动作缺任务 ID 时给出原因。"""
    result = _execute(FakeClient(), {}, "std.task_status")

    assert result.success is False
    assert "task_id" in result.error


def test_unknown_action_is_reported() -> None:
    """能力键最后一段不是标准动作时拒绝执行。"""
    result = _execute(FakeClient(), {}, "std.unknown")

    assert result.success is False
    assert "不支持" in result.error


def test_supports_capability_recognizes_standard_actions() -> None:
    """只有标准动作才算这个适配器支持的能力。"""
    adapter = StandardApiAdapter()

    assert adapter.supports_capability("std.task_create") is True
    assert adapter.supports_capability("nmr.start_task") is False
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_standard_api_adapter.py -q`
Expected: FAIL，错误是 `ModuleNotFoundError: No module named 'app.adapters.standard_api_adapter'`

- [ ] **Step 3: 给执行参数补上步骤 ID**

打开 `backend/app/domain/adapter.py`，把 `ExecutionParams` 改成：

```python
class ExecutionParams(BaseModel):
    """执行参数。"""

    run_id: str
    device_id: str
    capability_key: str
    config: dict = Field(default_factory=dict)
    confirm_params: dict = Field(default_factory=dict)
    # 步骤 ID，标准接口设备用它拼幂等键
    step_id: str = ""
```

- [ ] **Step 4: 实现适配器**

创建 `backend/app/adapters/standard_api_adapter.py`：

```python
"""SLS-PR-01 标准接口设备适配器。"""

import time

from app.adapters.standard_api_client import StandardApiClient, StandardApiError
from app.adapters.standard_api_config import (
    STANDARD_ACTIONS,
    action_suffix,
    build_standard_client,
)
from app.devices.registry import adapter
from app.domain.adapter import ExecutionAdapter, ExecutionParams, ExecutionResult

TASK_SUCCESS_STATE = "COMPLETED"
TASK_FAILED_STATE = "FAILED"
TASK_TERMINAL_STATES = frozenset({"COMPLETED", "FAILED", "CANCELED"})
DEFAULT_POLL_INTERVAL_SECONDS = 5.0
DEFAULT_TIMEOUT_SECONDS = 3600.0

# 时钟与睡眠单独命名，测试时替换成不等待的实现
_sleep = time.sleep
_clock = time.monotonic


def wait_for_task(
    client: StandardApiClient,
    task_id: str,
    *,
    poll_interval_seconds: float,
    timeout_seconds: float,
    stop_on_timeout: bool,
) -> dict:
    """轮询设备任务直到进入终态。

    Args:
        client: 标准设备接口客户端。
        task_id: 设备侧任务 ID。
        poll_interval_seconds: 轮询间隔（秒）。
        timeout_seconds: 最长等待（秒）。
        stop_on_timeout: 等待超时后是否停止设备上的任务。

    Returns:
        进入终态的任务对象。

    Raises:
        StandardApiError: 等待超时，或设备调用失败。
    """
    deadline = _clock() + max(float(timeout_seconds), 1.0)
    while True:
        task = client.get_task(task_id)
        if str(task.get("status") or "").upper() in TASK_TERMINAL_STATES:
            return task
        if _clock() >= deadline:
            if stop_on_timeout:
                try:
                    client.task_action("stop", task_id)
                except StandardApiError:
                    pass
            raise StandardApiError(
                f"等待设备任务完成超时（{int(timeout_seconds)} 秒）：{task_id}"
            )
        _sleep(max(float(poll_interval_seconds), 1.0))


@adapter("standard_api")
class StandardApiAdapter(ExecutionAdapter):
    """标准接口设备适配器。

    adapter_type 为 standard_api 的设备都走这里，按能力键最后一段分发给对应的设备接口。
    """

    adapter_type = "standard_api"

    def __init__(self, client_factory=None) -> None:
        """初始化适配器。

        Args:
            client_factory: 按设备标识构造客户端的函数，默认取设备实例配置；测试时可替换。
        """
        self._client_factory = client_factory or build_standard_client

    async def execute(self, params: ExecutionParams) -> ExecutionResult:
        """执行一次标准能力调用。

        Args:
            params: 执行参数。

        Returns:
            执行结果；设备调用失败或任务未成功结束时 success 为 False。
        """
        action = action_suffix(params.capability_key)
        try:
            client = self._client_factory(params.device_id)
            if action == "task_create":
                return ExecutionResult(
                    success=True,
                    data=self._create_task(client, params),
                )
            if action in ("task_start", "task_pause", "task_resume", "task_stop"):
                data = client.task_action(action, self._task_id(params.config))
            elif action == "task_status":
                data = client.get_task(self._task_id(params.config))
            elif action == "task_results":
                data = client.get_task_results(self._task_id(params.config))
            elif action == "task_files":
                data = client.get_task_files(self._task_id(params.config))
            elif action == "device_status":
                data = client.get_device_status()
            else:
                return ExecutionResult(
                    success=False,
                    error=f"标准接口设备不支持的能力：{params.capability_key}",
                )
            return ExecutionResult(success=True, data=data)
        except StandardApiError as exc:
            return ExecutionResult(success=False, error=exc.message)
        except (TypeError, ValueError) as exc:
            return ExecutionResult(success=False, error=f"标准接口调用参数错误：{exc}")

    async def cancel(self, run_id: str) -> bool:
        """取消运行，标准接口设备不支持按运行取消。

        Args:
            run_id: 运行标识。

        Returns:
            始终返回 False。
        """
        return False

    def supports_capability(self, capability_key: str) -> bool:
        """是否支持该能力。

        Args:
            capability_key: 能力标识。

        Returns:
            能力键最后一段是标准动作名时为 True。
        """
        return action_suffix(capability_key) in STANDARD_ACTIONS

    def _create_task(self, client: StandardApiClient, params: ExecutionParams) -> dict:
        """下发设备侧任务，按配置等待其完成。

        Args:
            client: 标准设备接口客户端。
            params: 执行参数，config 是画布任务节点的参数。

        Returns:
            等待时是带结果的终态摘要；不等待时是刚创建的任务。

        Raises:
            StandardApiError: 参数不合法、设备调用失败、任务失败或等待超时。
        """
        config = params.config or {}
        task_type = str(config.get("task_type") or "").strip()
        if not task_type:
            raise StandardApiError("下发任务缺少任务类型 task_type")
        task_params = config.get("params")
        if task_params is None:
            task_params = {}
        if not isinstance(task_params, dict):
            raise StandardApiError("任务参数 params 必须是对象")
        payload: dict = {
            "client_task_id": f"{params.run_id}:{params.step_id or 'task'}",
            "task_type": task_type,
            "params": task_params,
            "auto_start": bool(config.get("auto_start", True)),
        }
        if config.get("method_id"):
            payload["method_id"] = str(config["method_id"])
        if config.get("remark"):
            payload["remark"] = str(config["remark"])
        task = client.create_task(payload)
        task_id = str(task.get("task_id") or "")
        if not task_id:
            raise StandardApiError("设备没有返回任务 ID")
        if not bool(config.get("wait_until_done", True)):
            return {
                "task_id": task_id,
                "status": str(task.get("status") or ""),
                "task": task,
            }
        final = wait_for_task(
            client,
            task_id,
            poll_interval_seconds=float(
                config.get("poll_interval_seconds") or DEFAULT_POLL_INTERVAL_SECONDS
            ),
            timeout_seconds=float(
                config.get("timeout_seconds") or DEFAULT_TIMEOUT_SECONDS
            ),
            stop_on_timeout=bool(config.get("stop_on_timeout", True)),
        )
        status = str(final.get("status") or "").upper()
        if status != TASK_SUCCESS_STATE:
            error = final.get("error")
            reason = (
                str(error.get("message") or "")
                if isinstance(error, dict)
                else str(error or "")
            )
            label = "失败" if status == TASK_FAILED_STATE else "被取消"
            raise StandardApiError(
                f"设备任务{label}：{reason or status}"
            )
        result: dict = {
            "task_id": task_id,
            "status": status,
            "progress": final.get("progress"),
        }
        if final.get("result_ready"):
            try:
                result["result"] = client.get_task_results(task_id)
            except StandardApiError:
                pass
        return result

    @staticmethod
    def _task_id(config: dict) -> str:
        """读取参数里的设备侧任务 ID。

        Args:
            config: 步骤参数。

        Returns:
            设备侧任务 ID。

        Raises:
            StandardApiError: 没有填写任务 ID。
        """
        task_id = str((config or {}).get("task_id") or "").strip()
        if not task_id:
            raise StandardApiError("缺少设备侧任务 ID（task_id）")
        return task_id
```

- [ ] **Step 5: 登记适配器**

打开 `backend/app/adapters/adapter_service.py`，在 `from app.adapters import smartaccess_adapter as _smartaccess_adapter  # noqa: F401` 的下一行加：

```python
from app.adapters import standard_api_adapter as _standard_api_adapter  # noqa: F401
```

- [ ] **Step 6: 运行测试，确认通过**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_standard_api_adapter.py tests/test_workflow_runner.py tests/test_device_registry.py -q`
Expected: 全部通过，新增 13 个。

- [ ] **Step 7: 提交**

```bash
cd E:/github_project/SpecLabOS && git add backend/app/adapters/standard_api_adapter.py backend/app/adapters/adapter_service.py backend/app/domain/adapter.py backend/tests/test_standard_api_adapter.py
git commit -m "新增标准接口设备适配器" -m "- 按能力键分发给 SLS-PR-01 的设备接口，下发任务可等到任务完成再继续
- 任务失败、被取消、等待超时分别给出可读原因，超时后可选停止设备任务
- 执行参数补上步骤 ID，用于拼幂等键"
```

---

### Task 5: 模拟标准设备

一个实现了 SLS-PR-01 接口的小服务。任务按设定时长模拟运行，可指定模拟失败。不随主服务启动。

**Files:**
- Create: `backend/mock_devices/__init__.py`
- Create: `backend/mock_devices/standard_device.py`
- Create: `backend/tests/test_mock_standard_device.py`

**Interfaces:**
- Consumes: Task 4 的 `StandardApiAdapter`；Task 2 的 `StandardApiClient`、`StandardApiConfig`。
- Produces:
  - `mock_devices.standard_device.app`：FastAPI 应用，接口前缀 `/api/v1`。
  - `reset_for_test()`：清空任务并取消令牌。`set_token(token: str)`：设置后所有接口要求 `Authorization: Bearer <token>` 或 `X-API-Key`。
  - 任务参数里约定两个模拟用参数：`sim_duration_seconds`（运行时长，默认 5 秒）、`sim_fail`（为 True 时在六成进度处失败）。它们不会被当成任务参数回显。
  - 内置任务类型：`standard_acquire`（参数 `sample_name` 必填、`scans`、`solvent`）、`standard_clean`（参数 `cycles`）。
  - 启动命令：`cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m mock_devices.standard_device --port 8021`，可选 `--token`。

- [ ] **Step 1: 写失败的测试**

创建 `backend/tests/test_mock_standard_device.py`：

```python
"""模拟标准设备测试：设备自身的接口行为，以及适配器对它的端到端调用。"""

import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from app.adapters.standard_api_adapter import StandardApiAdapter
from app.adapters.standard_api_client import StandardApiClient, StandardApiConfig
from app.domain.adapter import ExecutionParams
from mock_devices.standard_device import app, reset_for_test, set_token

TERMINAL = {"COMPLETED", "FAILED", "CANCELED"}


@pytest.fixture
def client() -> TestClient:
    """每个用例独享一份干净的设备状态。"""
    reset_for_test()
    yield TestClient(app)
    reset_for_test()


def _create(client: TestClient, **overrides) -> dict:
    """下发一个立即完成的采集任务。"""
    payload = {
        "task_type": "standard_acquire",
        "params": {"sample_name": "S-1", "sim_duration_seconds": 0},
        "auto_start": True,
    }
    payload.update(overrides)
    response = client.post("/api/v1/tasks", json=payload)
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_device_info_declares_capabilities_and_task_types(client) -> None:
    """设备信息按标准返回能力声明与任务类型清单。"""
    body = client.get("/api/v1/device/info").json()

    assert body["code"] == 0
    info = body["data"]
    assert info["api_version"] == "1.0"
    assert [item["task_type"] for item in info["task_types"]] == [
        "standard_acquire",
        "standard_clean",
    ]
    assert info["task_types"][0]["params_schema"]["required"] == ["sample_name"]
    assert "task.create" in info["capabilities"]
    assert "task.stop" in info["capabilities"]


def test_task_runs_to_completion_and_returns_results(client) -> None:
    """任务运行到完成后，可以取到结果与文件清单。"""
    created = _create(client)

    assert created["status"] == "RUNNING"
    detail = client.get(f"/api/v1/tasks/{created['task_id']}").json()["data"]
    assert detail["status"] == "COMPLETED"
    assert detail["progress"] == 100
    assert detail["result_ready"] is True

    results = client.get(f"/api/v1/tasks/{created['task_id']}/results").json()["data"]
    assert results["status"] == "COMPLETED"
    assert results["data"]["params"]["sample_name"] == "S-1"
    assert results["file_ids"] == ["F-0001"]
    assert "sim_duration_seconds" not in results["data"]["params"]

    files = client.get(f"/api/v1/tasks/{created['task_id']}/files").json()["data"]
    assert files["total"] == 1


def test_create_task_is_idempotent_by_client_task_id(client) -> None:
    """同一个幂等键重复下发，返回同一个任务。"""
    first = _create(client, client_task_id="run-1:step-1", auto_start=False)
    second = _create(client, client_task_id="run-1:step-1", auto_start=False)

    assert first["task_id"] == second["task_id"]


def test_unknown_task_type_and_missing_param_are_rejected(client) -> None:
    """任务类型不存在、必填参数缺失都返回 40001。"""
    unknown = client.post(
        "/api/v1/tasks",
        json={"task_type": "nope", "params": {}, "auto_start": True},
    )
    missing = client.post(
        "/api/v1/tasks",
        json={"task_type": "standard_acquire", "params": {}, "auto_start": True},
    )

    assert unknown.status_code == 400
    assert unknown.json()["code"] == 40001
    assert missing.status_code == 400
    assert missing.json()["code"] == 40001
    assert "sample_name" in missing.json()["message"]


def test_illegal_transition_returns_conflict(client) -> None:
    """状态不允许的控制返回 40901；重复停止也返回 40901。"""
    created = _create(client, auto_start=False)
    task_id = created["task_id"]

    pause = client.post(f"/api/v1/tasks/{task_id}/pause")
    assert pause.status_code == 409
    assert pause.json()["code"] == 40901

    stopped = client.post(f"/api/v1/tasks/{task_id}/stop")
    assert stopped.status_code == 200
    assert stopped.json()["data"]["status"] == "CANCELED"

    again = client.post(f"/api/v1/tasks/{task_id}/stop")
    assert again.status_code == 409
    assert again.json()["code"] == 40901


def test_sim_fail_produces_failed_task_with_error(client) -> None:
    """指定模拟失败时任务进入 FAILED，并带上错误信息。"""
    created = _create(
        client,
        params={"sample_name": "S-2", "sim_duration_seconds": 0.2, "sim_fail": True},
    )

    detail = {}
    for _ in range(60):
        detail = client.get(f"/api/v1/tasks/{created['task_id']}").json()["data"]
        if detail["status"] in TERMINAL:
            break
        time.sleep(0.02)

    assert detail["status"] == "FAILED"
    assert "sim_fail" in detail["error"]["message"]

    results = client.get(f"/api/v1/tasks/{created['task_id']}/results")
    assert results.status_code == 200
    assert results.json()["data"]["data"] == {}


def test_results_are_not_ready_while_task_is_running(client) -> None:
    """任务还没结束时取结果返回 40901。"""
    created = _create(client, params={"sample_name": "S-3", "sim_duration_seconds": 30})

    response = client.get(f"/api/v1/tasks/{created['task_id']}/results")

    assert response.status_code == 409
    assert response.json()["code"] == 40901


def test_token_is_enforced_when_configured() -> None:
    """设置了令牌后，没带或带错令牌都是 40101。"""
    reset_for_test()
    set_token("secret")
    client = TestClient(app)
    try:
        anonymous = client.get("/api/v1/device/info")
        assert anonymous.status_code == 401
        assert anonymous.json()["code"] == 40101

        ok = client.get("/api/v1/device/info", headers={"Authorization": "Bearer secret"})
        assert ok.status_code == 200
    finally:
        reset_for_test()


def _bridge(client: TestClient):
    """把客户端的 HTTP 调用转给内存里的模拟设备。"""

    def request(method, url, json=None, headers=None, timeout=None):
        return client.request(method, url.replace("http://mock", ""), json=json, headers=headers)

    return request


def test_adapter_runs_task_against_mock_end_to_end(client) -> None:
    """适配器不经过网络，直接对模拟设备走完下发、等待、取结果。"""
    adapter = StandardApiAdapter(
        client_factory=lambda device_id: StandardApiClient(
            StandardApiConfig(base_url="http://mock"),
            requester=_bridge(client),
        )
    )

    result = asyncio.run(
        adapter.execute(
            ExecutionParams(
                run_id="run-9",
                device_id="mock",
                capability_key="mock.task_create",
                config={
                    "task_type": "standard_acquire",
                    "params": {"sample_name": "S-9", "scans": 8, "sim_duration_seconds": 0},
                    "auto_start": True,
                    "wait_until_done": True,
                },
                step_id="step-1",
            )
        )
    )

    assert result.success is True
    assert result.data["status"] == "COMPLETED"
    assert result.data["result"]["data"]["params"]["sample_name"] == "S-9"
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_mock_standard_device.py -q`
Expected: FAIL，错误是 `ModuleNotFoundError: No module named 'mock_devices'`

- [ ] **Step 3: 实现模拟设备**

创建 `backend/mock_devices/__init__.py`：

```python
"""开发与测试用的模拟设备。"""
```

创建 `backend/mock_devices/standard_device.py`：

```python
"""模拟标准接口设备。

按 SLS-PR-01 实现设备侧接口，任务按设定的时长模拟运行。用于开发自测、
后端端到端测试，也可以作为设备厂商实现标准接口时的参考。不随主服务启动。

启动方式：

    cd backend && conda run -n SpecLabOS python -m mock_devices.standard_device --port 8021
"""

import argparse
import threading
import time
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

app = FastAPI(title="Mock Standard Device")

DEVICE_ID = "mock-standard-device-01"
DEFAULT_DURATION_SECONDS = 5.0
TERMINAL_STATES = {"COMPLETED", "FAILED", "CANCELED"}

TASK_TYPES: list[dict[str, Any]] = [
    {
        "task_type": "standard_acquire",
        "name": "标准采集",
        "params_schema": {
            "type": "object",
            "properties": {
                "sample_name": {"type": "string", "description": "样品名称"},
                "scans": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 1024,
                    "default": 64,
                    "description": "扫描次数",
                },
                "solvent": {
                    "type": "string",
                    "enum": ["CDCl3", "DMSO", "D2O"],
                    "default": "CDCl3",
                    "description": "溶剂",
                },
            },
            "required": ["sample_name"],
        },
        "result_schema": {"type": "object"},
    },
    {
        "task_type": "standard_clean",
        "name": "清洗",
        "params_schema": {
            "type": "object",
            "properties": {
                "cycles": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 10,
                    "default": 1,
                    "description": "清洗次数",
                },
            },
        },
        "result_schema": {"type": "object"},
    },
]

HTTP_STATUS_BY_CODE: dict[int, int] = {
    40001: 400,
    40101: 401,
    40301: 403,
    40401: 404,
    40901: 409,
    41001: 405,
    41002: 409,
    42001: 422,
    50001: 500,
}

_LOCK = threading.Lock()
_TASKS: dict[str, dict[str, Any]] = {}
_TOKEN = ""


class DeviceError(Exception):
    """按标准包络返回的业务错误。"""

    def __init__(self, code: int, message: str) -> None:
        """初始化业务错误。

        Args:
            code: 标准业务码。
            message: 人类可读的中文描述。
        """
        super().__init__(message)
        self.code = code
        self.message = message


class TaskCreateRequest(BaseModel):
    """创建任务的请求体，字段同 SLS-PR-01 的 POST /tasks。"""

    client_task_id: str | None = None
    task_type: str
    method_id: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    auto_start: bool = False
    priority: int = 0
    callback_url: str | None = None
    remark: str | None = None


def _now_text() -> str:
    """返回当前 UTC 的 ISO 8601 时间。"""
    return datetime.now(timezone.utc).isoformat()


def _ok(data: Any) -> dict:
    """包一层成功包络。"""
    return {"code": 0, "message": "ok", "data": data, "timestamp": _now_text()}


@app.exception_handler(DeviceError)
async def _handle_device_error(request, exc: DeviceError) -> JSONResponse:
    """把业务错误写成标准的错误包络。"""
    return JSONResponse(
        status_code=HTTP_STATUS_BY_CODE.get(exc.code, 400),
        content={
            "code": exc.code,
            "message": exc.message,
            "data": None,
            "timestamp": _now_text(),
        },
    )


def reset_for_test() -> None:
    """清空全部任务并取消令牌，测试用。"""
    global _TOKEN
    with _LOCK:
        _TASKS.clear()
    _TOKEN = ""


def set_token(token: str) -> None:
    """设置访问令牌；为空串时不校验。

    Args:
        token: 令牌。
    """
    global _TOKEN
    _TOKEN = token


def _authorize(
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None),
) -> None:
    """校验令牌；没有设置令牌时放行。

    Args:
        authorization: Authorization 请求头。
        x_api_key: X-API-Key 请求头。

    Raises:
        DeviceError: 令牌缺失或不匹配。
    """
    if not _TOKEN:
        return
    if authorization == f"Bearer {_TOKEN}" or x_api_key == _TOKEN:
        return
    raise DeviceError(40101, "认证失败：Token 缺失、无效或已过期")


router = APIRouter(prefix="/api/v1", dependencies=[Depends(_authorize)])


def _public(task: dict[str, Any]) -> dict[str, Any]:
    """去掉以下划线开头的内部字段。"""
    return {key: value for key, value in task.items() if not key.startswith("_")}


def _get_locked(task_id: str) -> dict[str, Any]:
    """在持锁时取任务；需要调用方已经持有 _LOCK。

    Args:
        task_id: 任务 ID。

    Returns:
        任务对象。

    Raises:
        DeviceError: 任务不存在。
    """
    task = _TASKS.get(task_id)
    if task is None:
        raise DeviceError(40401, f"任务不存在：{task_id}")
    return task


def _start_locked(task: dict[str, Any]) -> None:
    """在持锁时把任务从已创建切到运行中。"""
    task["status"] = "RUNNING"
    task["started_at"] = _now_text()
    task["_started_at"] = time.monotonic()
    task["step"] = "模拟执行"


def _advance_locked(task: dict[str, Any]) -> None:
    """在持锁时按经过的时间推进任务状态。"""
    if task["status"] != "RUNNING":
        return
    elapsed = time.monotonic() - task["_started_at"]
    duration = task["_duration"]
    if task["_sim_fail"] and elapsed >= duration * 0.6:
        task["status"] = "FAILED"
        task["progress"] = 60
        task["ended_at"] = _now_text()
        task["step"] = ""
        task["error"] = {
            "code": "E-SIM-01",
            "message": "模拟失败：由任务参数 sim_fail 触发",
        }
        return
    task["progress"] = min(99, int(elapsed / duration * 100)) if duration > 0 else 99
    if elapsed >= duration:
        task["status"] = "COMPLETED"
        task["progress"] = 100
        task["ended_at"] = _now_text()
        task["result_ready"] = True
        task["step"] = ""


def _refresh(task_id: str) -> dict[str, Any]:
    """推进并返回任务的对外视图。

    Args:
        task_id: 任务 ID。

    Returns:
        不含内部字段的任务对象。
    """
    with _LOCK:
        task = _get_locked(task_id)
        _advance_locked(task)
        return _public(task)


def _validate_params(definition: dict[str, Any], params: dict[str, Any]) -> None:
    """按任务类型校验必填项与枚举取值。

    Args:
        definition: 任务类型定义。
        params: 任务参数。

    Raises:
        DeviceError: 必填参数缺失或取值不在枚举里。
    """
    schema = definition.get("params_schema") or {}
    for name in schema.get("required") or []:
        if params.get(name) in (None, ""):
            raise DeviceError(40001, f"参数校验失败：缺少必填参数 {name}")
    for name, prop in (schema.get("properties") or {}).items():
        choices = prop.get("enum")
        if choices and name in params and params[name] not in choices:
            raise DeviceError(
                40001,
                f"参数校验失败：{name} 只能取 {'、'.join(map(str, choices))}",
            )


@router.get("/device/info")
def device_info() -> dict:
    """返回设备信息与能力声明。"""
    return _ok(
        {
            "device_id": DEVICE_ID,
            "vendor": "示例仪器",
            "model": "MockStandard",
            "serial_number": "SN-MOCK-001",
            "firmware_version": "1.0.0",
            "api_version": "1.0",
            "capabilities": [
                "task.create",
                "task.stop",
                "task.start",
                "task.pause",
                "task.resume",
                "task.list",
            ],
            "task_types": TASK_TYPES,
            "support_callback": False,
            "support_queue": False,
            "description": "模拟标准接口设备，只用于开发与测试",
        }
    )


@router.get("/device/status")
def device_status() -> dict:
    """返回设备实时状态；有任务在运行时为 BUSY。"""
    with _LOCK:
        busy = any(task["status"] == "RUNNING" for task in _TASKS.values())
    return _ok(
        {
            "device_id": DEVICE_ID,
            "status": "BUSY" if busy else "IDLE",
            "current_task_id": None,
            "error": None,
            "components": [],
            "updated_at": _now_text(),
        }
    )


@router.post("/tasks")
def create_task(payload: TaskCreateRequest) -> dict:
    """创建任务；同一 client_task_id 重复提交返回已有任务。"""
    definition = next(
        (item for item in TASK_TYPES if item["task_type"] == payload.task_type),
        None,
    )
    if definition is None:
        raise DeviceError(40001, f"参数校验失败：不支持的任务类型 {payload.task_type}")
    _validate_params(definition, payload.params)
    with _LOCK:
        if payload.client_task_id:
            for existing in _TASKS.values():
                if existing["client_task_id"] == payload.client_task_id:
                    return _ok(_public(existing))
        task_id = f"T-{uuid4().hex[:12].upper()}"
        task: dict[str, Any] = {
            "task_id": task_id,
            "client_task_id": payload.client_task_id,
            "task_type": payload.task_type,
            "status": "CREATED",
            "progress": 0,
            "step": "",
            "eta": None,
            "params": {
                key: value
                for key, value in payload.params.items()
                if not key.startswith("sim_")
            },
            "error": None,
            "created_at": _now_text(),
            "started_at": None,
            "ended_at": None,
            "result_ready": False,
            "_duration": max(
                float(payload.params.get("sim_duration_seconds", DEFAULT_DURATION_SECONDS)),
                0.0,
            ),
            "_sim_fail": bool(payload.params.get("sim_fail", False)),
            "_started_at": 0.0,
        }
        _TASKS[task_id] = task
        if payload.auto_start:
            _start_locked(task)
        return _ok(_public(task))


@router.get("/tasks")
def list_tasks() -> dict:
    """按创建时间倒序返回任务列表。"""
    with _LOCK:
        items = [_public(task) for task in _TASKS.values()]
    items.sort(key=lambda item: item["created_at"], reverse=True)
    return _ok({"items": items, "page": 1, "page_size": 100, "total": len(items)})


@router.get("/tasks/{task_id}")
def get_task(task_id: str) -> dict:
    """返回任务详情。"""
    return _ok(_refresh(task_id))


@router.post("/tasks/{task_id}/start")
def start_task(task_id: str) -> dict:
    """启动已创建的任务；重复启动返回当前状态。"""
    with _LOCK:
        task = _get_locked(task_id)
        if task["status"] == "RUNNING":
            return _ok(_public(task))
        if task["status"] != "CREATED":
            raise DeviceError(40901, f"状态冲突：任务当前是 {task['status']}，不能启动")
        _start_locked(task)
        return _ok(_public(task))


@router.post("/tasks/{task_id}/pause")
def pause_task(task_id: str) -> dict:
    """暂停运行中的任务，记下剩余时长。"""
    with _LOCK:
        task = _get_locked(task_id)
        if task["status"] == "PAUSED":
            return _ok(_public(task))
        if task["status"] != "RUNNING":
            raise DeviceError(40901, f"状态冲突：任务当前是 {task['status']}，不能暂停")
        _advance_locked(task)
        if task["status"] != "RUNNING":
            return _ok(_public(task))
        task["_remaining"] = max(
            task["_duration"] - (time.monotonic() - task["_started_at"]),
            0.0,
        )
        task["status"] = "PAUSED"
        return _ok(_public(task))


@router.post("/tasks/{task_id}/resume")
def resume_task(task_id: str) -> dict:
    """恢复已暂停的任务；运行中的任务直接返回。"""
    with _LOCK:
        task = _get_locked(task_id)
        if task["status"] == "RUNNING":
            return _ok(_public(task))
        if task["status"] != "PAUSED":
            raise DeviceError(40901, f"状态冲突：任务当前是 {task['status']}，不能继续")
        task["_duration"] = task.pop("_remaining", task["_duration"])
        _start_locked(task)
        return _ok(_public(task))


@router.post("/tasks/{task_id}/stop")
def stop_task(task_id: str) -> dict:
    """停止任务；已结束的任务再停止返回状态冲突。"""
    with _LOCK:
        task = _get_locked(task_id)
        if task["status"] in TERMINAL_STATES:
            raise DeviceError(40901, f"状态冲突：任务已是终态 {task['status']}，不能停止")
        task["status"] = "CANCELED"
        task["ended_at"] = _now_text()
        task["step"] = ""
        return _ok(_public(task))


@router.get("/tasks/{task_id}/results")
def get_results(task_id: str) -> dict:
    """返回任务结果；未就绪时返回 40901，失败或取消的任务返回空结果。"""
    task = _refresh(task_id)
    if task["status"] in ("FAILED", "CANCELED"):
        return _ok({"task_id": task_id, "status": task["status"], "metrics": [], "data": {}})
    if task["status"] != "COMPLETED" or not task["result_ready"]:
        raise DeviceError(40901, "状态冲突：任务结果尚未就绪")
    return _ok(
        {
            "task_id": task_id,
            "status": task["status"],
            "metrics": [
                {
                    "key": "scans",
                    "name": "扫描次数",
                    "value": task["params"].get("scans", 64),
                    "unit": "次",
                }
            ],
            "data": {"task_type": task["task_type"], "params": task["params"], "mock": True},
            "file_ids": ["F-0001"],
        }
    )


@router.get("/tasks/{task_id}/files")
def list_files(task_id: str) -> dict:
    """返回任务的结果文件清单。"""
    task = _refresh(task_id)
    if task["status"] != "COMPLETED":
        raise DeviceError(40901, "状态冲突：任务没有产生结果文件")
    return _ok(
        {
            "items": [
                {
                    "file_id": "F-0001",
                    "name": f"{task_id}-result.csv",
                    "format": "csv",
                    "size": 32,
                    "category": "report",
                    "checksum": None,
                    "created_at": task["ended_at"],
                }
            ],
            "page": 1,
            "page_size": 20,
            "total": 1,
        }
    )


@router.get("/tasks/{task_id}/files/{file_id}/download")
def download_file(task_id: str, file_id: str) -> Response:
    """下载结果文件，返回文本内容而不是 JSON 包络。"""
    task = _refresh(task_id)
    if file_id != "F-0001" or task["status"] != "COMPLETED":
        raise HTTPException(status_code=404, detail="文件不存在")
    content = f"task,{task_id}\nstatus,COMPLETED\n"
    return Response(
        content=content,
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="{task_id}-result.csv"',
            "Content-Length": str(len(content.encode("utf-8"))),
        },
    )


# 路由必须先全部登记到 router 上，再挂到应用：include_router 只复制调用当时已有的路由
app.include_router(router)


def main() -> None:
    """解析参数并启动模拟设备。"""
    parser = argparse.ArgumentParser(description="模拟 SLS-PR-01 标准接口设备")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址")
    parser.add_argument("--port", type=int, default=8021, help="监听端口")
    parser.add_argument("--token", default="", help="访问令牌，为空时不校验")
    args = parser.parse_args()
    set_token(args.token)

    import uvicorn

    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: 运行测试，确认通过**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_mock_standard_device.py -q`
Expected: `8 passed`

- [ ] **Step 5: 提交**

```bash
cd E:/github_project/SpecLabOS && git add backend/mock_devices/__init__.py backend/mock_devices/standard_device.py backend/tests/test_mock_standard_device.py
git commit -m "新增模拟标准接口设备" -m "- 按 SLS-PR-01 实现设备信息、状态、任务下发、控制、结果与文件接口
- 任务按设定时长模拟运行，可指定模拟失败
- 不随主服务启动，供开发自测、后端端到端测试与厂商参考"
```

---

### Task 6: 设备能力目录与目录接口

画布的节点库和校验都靠这份目录：设备有哪些能力、各自的参数定义；标准接口设备还有任务类型清单。目录带一个版本号，用来判断模板是否"待复核"。

**Files:**
- Create: `backend/app/services/device_catalog_service.py`
- Modify: `backend/app/api/routes/devices.py`（import 区、`list_device_actions` 之后加路由）
- Create: `backend/tests/test_device_catalog.py`

**Interfaces:**
- Consumes: `DeviceService.get_device`、`DeviceService.list_actions`；Task 3 的 `build_standard_client`、`STANDARD_ADAPTER_TYPE`。
- Produces:
  - `build_device_catalog(device_key: str, *, info_fetcher=None) -> dict | None`。返回的目录字段：`device_key`、`name`、`standard`、`adapter_type`、`actions`（每项 `action_key`、`name`、`description`、`step_mode`、`parameter_schema`）、`task_types`（每项 `task_type`、`name`、`params_schema`、`result_schema`）、`supported_actions`、`info_available`、`revision`。
  - `compute_catalog_revision(catalog: dict) -> str`，形如 `sha256:<十六进制>`。
  - `is_stale_template(template: dict, catalog: dict | None) -> bool`。
  - `clear_device_info_cache()`。
  - 接口 `GET /api/devices/{device_key}/catalog`，设备不存在返回 404。

- [ ] **Step 1: 写失败的测试**

创建 `backend/tests/test_device_catalog.py`：

```python
"""设备能力目录测试。"""

import pytest
from fastapi.testclient import TestClient

from app.adapters.standard_api_client import StandardApiError
from app.adapters.standard_capabilities import (
    standard_capability_definitions,
    standard_capability_keys,
)
from app.devices import load_builtin_devices
from app.devices.registry import (
    register_capability,
    register_device,
    unregister_capability,
    unregister_device,
)
from app.domain.device import DeviceResource
from app.services.device_catalog_service import (
    build_device_catalog,
    clear_device_info_cache,
    is_stale_template,
)
from main import app

STD_DEVICE_ID = "std-catalog-device"
STD_CATEGORY = "标准测试设备"

INFO = {
    "device_id": "std-1",
    "capabilities": ["task.create", "task.stop", "task.start"],
    "task_types": [
        {
            "task_type": "acquire",
            "name": "采集",
            "params_schema": {
                "type": "object",
                "properties": {"sample_name": {"type": "string"}},
                "required": ["sample_name"],
            },
        },
        {"task_type": "clean", "name": "清洗"},
    ],
}


@pytest.fixture
def standard_device():
    """登记一台临时的标准接口设备，用完注销。"""
    load_builtin_devices()
    register_device(
        DeviceResource(
            device_id=STD_DEVICE_ID,
            name="标准设备",
            category=STD_CATEGORY,
            adapter_type="standard_api",
            capabilities=[],
        )
    )
    for capability in standard_capability_definitions("std", STD_CATEGORY):
        register_capability(capability)
    yield
    unregister_device(STD_DEVICE_ID)
    for key in standard_capability_keys("std"):
        unregister_capability(key)
    clear_device_info_cache()


def test_legacy_device_catalog_lists_visible_actions() -> None:
    """历史接口设备的目录来自代码注册的能力，不含隐藏动作。"""
    load_builtin_devices()

    catalog = build_device_catalog("nmr_2278")

    keys = [item["action_key"] for item in catalog["actions"]]
    assert catalog["standard"] is False
    assert catalog["task_types"] == []
    assert "nmr.start_task" in keys
    assert "nmr.health_check" not in keys
    start_task = next(item for item in catalog["actions"] if item["action_key"] == "nmr.start_task")
    assert start_task["parameter_schema"]["required"] == ["batch_id"]
    assert catalog["revision"].startswith("sha256:")


def test_standard_device_catalog_uses_device_info(standard_device) -> None:
    """标准接口设备的目录带上任务类型清单和支持的动作。"""

    def fetcher(device_id: str) -> dict:
        assert device_id == STD_DEVICE_ID
        return INFO

    catalog = build_device_catalog(STD_DEVICE_ID, info_fetcher=fetcher)

    assert catalog["standard"] is True
    assert catalog["info_available"] is True
    assert catalog["supported_actions"] == ["task.create", "task.stop", "task.start"]
    assert [item["task_type"] for item in catalog["task_types"]] == ["acquire", "clean"]
    assert catalog["task_types"][0]["params_schema"]["required"] == ["sample_name"]
    assert catalog["task_types"][1]["params_schema"] == {"type": "object"}
    assert "std.task_create" in [item["action_key"] for item in catalog["actions"]]


def test_standard_device_catalog_falls_back_when_info_unavailable(standard_device) -> None:
    """设备信息取不到时按 L0 处理并标出不可用。"""
    catalog = build_device_catalog(STD_DEVICE_ID, info_fetcher=lambda device_id: None)

    assert catalog["info_available"] is False
    assert catalog["task_types"] == []
    assert catalog["supported_actions"] == ["task.create", "task.stop"]


def test_revision_changes_only_with_schema_changes(standard_device) -> None:
    """参数定义或任务类型变了版本才变；改显示名不算。"""
    first = build_device_catalog(STD_DEVICE_ID, info_fetcher=lambda device_id: INFO)
    renamed = dict(INFO)
    renamed["task_types"] = [dict(INFO["task_types"][0], name="新名字"), INFO["task_types"][1]]
    second = build_device_catalog(STD_DEVICE_ID, info_fetcher=lambda device_id: renamed)
    changed = dict(INFO)
    changed["task_types"] = [
        {
            "task_type": "acquire",
            "name": "采集",
            "params_schema": {
                "type": "object",
                "properties": {"sample_name": {"type": "string"}, "scans": {"type": "integer"}},
                "required": ["sample_name"],
            },
        },
        INFO["task_types"][1],
    ]
    third = build_device_catalog(STD_DEVICE_ID, info_fetcher=lambda device_id: changed)

    assert first["revision"] == second["revision"]
    assert third["revision"] != first["revision"]


def test_is_stale_template_compares_revisions(standard_device) -> None:
    """模板记录的版本与设备当前版本不一致才算待复核。"""
    catalog = build_device_catalog(STD_DEVICE_ID, info_fetcher=lambda device_id: INFO)

    assert is_stale_template({"catalog_revision": catalog["revision"]}, catalog) is False
    assert is_stale_template({"catalog_revision": "sha256:old"}, catalog) is True
    assert is_stale_template({"catalog_revision": "sha256:old"}, None) is False
    assert is_stale_template({}, catalog) is False


def test_device_info_is_cached_and_survives_offline(standard_device, monkeypatch) -> None:
    """设备信息按缓存有效期复用；设备离线时沿用上一次成功的结果。"""
    calls = {"count": 0}

    class FakeInfoClient:
        def get_device_info(self) -> dict:
            calls["count"] += 1
            return INFO

    def broken_client(device_id: str):
        raise StandardApiError("设备连接失败")

    monkeypatch.setattr(
        "app.adapters.standard_api_config.build_standard_client",
        lambda device_id: FakeInfoClient(),
    )
    first = build_device_catalog(STD_DEVICE_ID)
    second = build_device_catalog(STD_DEVICE_ID)
    assert calls["count"] == 1
    assert first["revision"] == second["revision"]

    monkeypatch.setattr(
        "app.adapters.standard_api_config.build_standard_client",
        broken_client,
    )
    offline = build_device_catalog(STD_DEVICE_ID)
    assert offline["info_available"] is True
    assert offline["task_types"] == first["task_types"]


def test_catalog_route_returns_catalog() -> None:
    """目录接口返回带版本的设备能力目录。"""
    client = TestClient(app)

    response = client.get("/api/devices/nmr_2278/catalog")

    assert response.status_code == 200
    body = response.json()
    assert body["device_key"] == "nmr_2278"
    assert body["revision"].startswith("sha256:")
    assert "actions" in body and "task_types" in body


def test_catalog_route_rejects_unknown_device() -> None:
    """设备不存在时返回 404。"""
    client = TestClient(app)

    assert client.get("/api/devices/no-such-device/catalog").status_code == 404
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_device_catalog.py -q`
Expected: FAIL，错误是 `ModuleNotFoundError: No module named 'app.services.device_catalog_service'`

- [ ] **Step 3: 实现能力目录**

创建 `backend/app/services/device_catalog_service.py`：

```python
"""设备能力目录：画布节点库与校验的数据来源。"""

import hashlib
import json
import threading
import time
from typing import Any, Callable

from app.adapters.standard_api_config import STANDARD_ADAPTER_TYPE

DEVICE_INFO_TTL_SECONDS = 300.0
L0_SUPPORTED_ACTIONS: tuple[str, ...] = ("task.create", "task.stop")

_INFO_CACHE: dict[str, tuple[float, dict]] = {}
_LAST_GOOD_INFO: dict[str, dict] = {}
_INFO_LOCK = threading.Lock()


def compute_catalog_revision(catalog: dict) -> str:
    """计算能力目录的版本。

    只取影响画布的内容：能力的参数定义和任务类型清单，展示名称变了不算。

    Args:
        catalog: 设备能力目录。

    Returns:
        形如 sha256:<十六进制> 的版本。
    """
    payload = {
        "actions": [
            {
                "action_key": item.get("action_key"),
                "parameter_schema": item.get("parameter_schema"),
            }
            for item in catalog.get("actions") or []
        ],
        "task_types": [
            {
                "task_type": item.get("task_type"),
                "params_schema": item.get("params_schema"),
                "result_schema": item.get("result_schema"),
            }
            for item in catalog.get("task_types") or []
        ],
    }
    serialized = json.dumps(
        payload,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    )
    digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


def is_stale_template(template: dict, catalog: dict | None) -> bool:
    """判断模板记录的能力目录版本是否已被设备当前目录取代。

    Args:
        template: 模板记录，带 catalog_revision。
        catalog: 设备当前的能力目录；取不到时为 None。

    Returns:
        模板与设备都记录了版本且不相等时为 True。
    """
    revision = str((template or {}).get("catalog_revision") or "")
    if not revision or catalog is None:
        return False
    current = str(catalog.get("revision") or "")
    return bool(current) and current != revision


def build_device_catalog(
    device_key: str,
    *,
    info_fetcher: Callable[[str], dict | None] | None = None,
) -> dict | None:
    """构建一台设备的能力目录。

    Args:
        device_key: 设备标识。
        info_fetcher: 读取标准设备信息的函数，入参是设备标识；测试时替换，
            默认调设备接口并缓存。

    Returns:
        能力目录；设备不存在时为 None。
    """
    from app.runtime import get_device_service  # 延迟导入，避免装配时循环引用

    device_service = get_device_service()
    device = device_service.get_device(device_key)
    if device is None:
        return None
    actions = [
        {
            "action_key": capability.capability_key,
            "name": capability.name,
            "description": capability.description,
            "step_mode": capability.step_mode,
            "parameter_schema": capability.parameter_schema,
        }
        for capability in device_service.list_actions(device_key)
    ]
    standard = device.adapter_type == STANDARD_ADAPTER_TYPE
    catalog: dict[str, Any] = {
        "device_key": device.device_id,
        "name": device.name,
        "standard": standard,
        "adapter_type": device.adapter_type or "local",
        "actions": actions,
        "task_types": [],
        "supported_actions": [],
        "info_available": True,
    }
    if standard:
        info = _load_device_info(device.device_id, info_fetcher=info_fetcher)
        if info is None:
            catalog["info_available"] = False
            catalog["supported_actions"] = list(L0_SUPPORTED_ACTIONS)
        else:
            catalog["task_types"] = _normalize_task_types(info.get("task_types"))
            catalog["supported_actions"] = [
                str(item) for item in info.get("capabilities") or []
            ]
    catalog["revision"] = compute_catalog_revision(catalog)
    return catalog


def clear_device_info_cache() -> None:
    """清空标准设备信息的缓存，测试用。"""
    with _INFO_LOCK:
        _INFO_CACHE.clear()
        _LAST_GOOD_INFO.clear()


def _load_device_info(
    device_id: str,
    *,
    info_fetcher: Callable[[str], dict | None] | None = None,
) -> dict | None:
    """读取标准设备信息。

    Args:
        device_id: 设备标识。
        info_fetcher: 外部传入的读取函数；为 None 时调设备接口并按缓存有效期复用。

    Returns:
        设备信息；取不到时返回上一次成功的结果，从没取到过则为 None。
    """
    if info_fetcher is not None:
        return info_fetcher(device_id)
    with _INFO_LOCK:
        cached = _INFO_CACHE.get(device_id)
        if cached is not None and cached[0] > time.monotonic():
            return cached[1]
    try:
        from app.adapters.standard_api_config import build_standard_client

        info = build_standard_client(device_id).get_device_info()
    except Exception:  # noqa: BLE001 - 离线、未配置地址等都按取不到处理
        with _INFO_LOCK:
            return _LAST_GOOD_INFO.get(device_id)
    with _INFO_LOCK:
        _INFO_CACHE[device_id] = (time.monotonic() + DEVICE_INFO_TTL_SECONDS, info)
        _LAST_GOOD_INFO[device_id] = info
    return info


def _normalize_task_types(raw: Any) -> list[dict]:
    """把设备返回的任务类型清单整理成统一形状。

    Args:
        raw: 设备信息里的 task_types。

    Returns:
        每项含 task_type、name、params_schema、result_schema。
    """
    items: list[dict] = []
    for item in raw or []:
        if not isinstance(item, dict) or not item.get("task_type"):
            continue
        schema = item.get("params_schema")
        result_schema = item.get("result_schema")
        items.append(
            {
                "task_type": str(item["task_type"]),
                "name": str(item.get("name") or item["task_type"]),
                "params_schema": schema if isinstance(schema, dict) else {"type": "object"},
                "result_schema": (
                    result_schema if isinstance(result_schema, dict) else {}
                ),
            }
        )
    return items
```

- [ ] **Step 4: 加目录接口**

打开 `backend/app/api/routes/devices.py`。在 import 区 `from app.services.device_permission_service import DevicePermissionService` 的下一行加：

```python
from app.services.device_catalog_service import build_device_catalog
```

在 `list_device_actions` 函数之后（`@router.post("/{device_key}/camera-focus")` 之前）加：

```python
@router.get("/{device_key}/catalog")
def get_device_catalog(device_key: str) -> dict:
    """返回设备的画布能力目录：能力、任务类型与目录版本。"""
    catalog = build_device_catalog(device_key)
    if catalog is None:
        raise HTTPException(status_code=404, detail="设备不存在")
    return catalog
```

- [ ] **Step 5: 运行测试，确认通过**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_device_catalog.py tests/test_device_routes.py -q`
Expected: 全部通过，新增 8 个。

- [ ] **Step 6: 提交**

```bash
cd E:/github_project/SpecLabOS && git add backend/app/services/device_catalog_service.py backend/app/api/routes/devices.py backend/tests/test_device_catalog.py
git commit -m "新增设备能力目录" -m "- 汇总设备可用于画布的能力与参数定义，标准接口设备另带任务类型清单
- 目录带内容版本，用于判断模板是否待复核
- 新增 GET /api/devices/{device_key}/catalog"
```

---

### Task 7: 标准接口设备的设备状态

设备监控现在靠端口探测或各设备自己的健康接口。标准接口设备改读 `GET /device/status`。

**Files:**
- Modify: `backend/app/services/device_status_service.py`（import 区、`refresh_device`、新增私有方法）
- Create: `backend/tests/test_standard_device_status.py`

**Interfaces:**
- Consumes: Task 2 的 `StandardApiError`；Task 3 的 `STANDARD_ADAPTER_TYPE`、`build_standard_client`。
- Produces: `DeviceStatusService.refresh_device` 对 `adapter_type == "standard_api"` 的设备调设备状态接口。映射：`IDLE` 对应空闲，`BUSY` 对应运行中，`MAINTENANCE` 对应维护（`maintenance_status` 置为 `maintenance`），`ERROR` 对应错误；连不上记离线；认证失败记在线但执行状态为错误。

- [ ] **Step 1: 写失败的测试**

创建 `backend/tests/test_standard_device_status.py`：

```python
"""标准接口设备的设备状态读取测试。"""

import pytest

from app.adapters.standard_api_client import StandardApiError
from app.domain.device import DeviceResource
from app.services import device_status_service
from app.services.device_status_service import DeviceStatusService


class FakeClient:
    """内存版标准设备客户端，只实现状态查询。"""

    def __init__(self, result: dict | None = None, error: StandardApiError | None = None) -> None:
        """初始化客户端，result 与 error 二选一。"""
        self._result = result or {}
        self._error = error
        self.timeout: float | None = None

    def with_timeout(self, timeout_seconds: float) -> "FakeClient":
        """记下超时时间并返回自身。"""
        self.timeout = timeout_seconds
        return self

    def get_device_status(self) -> dict:
        """返回预设状态，或抛出预设错误。"""
        if self._error is not None:
            raise self._error
        return dict(self._result)


def _device() -> DeviceResource:
    """构造一台标准接口设备。"""
    return DeviceResource(
        device_id="std-status-device",
        name="标准设备",
        category="标准测试设备",
        adapter_type="standard_api",
    )


@pytest.mark.parametrize(
    "device_status, execution, maintenance",
    [
        ("IDLE", "idle", "available"),
        ("BUSY", "running", "available"),
        ("MAINTENANCE", "idle", "maintenance"),
        ("ERROR", "error", "available"),
    ],
)
def test_standard_device_status_is_mapped(
    monkeypatch,
    device_status: str,
    execution: str,
    maintenance: str,
) -> None:
    """设备状态映射到平台的状态字段。"""
    client = FakeClient(result={"status": device_status})
    monkeypatch.setattr(
        device_status_service,
        "build_standard_client",
        lambda device_id: client,
    )
    device = _device()

    DeviceStatusService().refresh_device(device)

    assert device.connection_status == "online"
    assert device.execution_status == execution
    assert device.maintenance_status == maintenance
    assert "standard_api" in device.status_sources
    assert client.timeout is not None


def test_unreachable_standard_device_is_offline(monkeypatch) -> None:
    """设备连不上时记离线。"""
    client = FakeClient(error=StandardApiError("设备连接失败：/device/status"))
    monkeypatch.setattr(
        device_status_service,
        "build_standard_client",
        lambda device_id: client,
    )
    device = _device()

    DeviceStatusService().refresh_device(device)

    assert device.connection_status == "offline"
    assert "设备连接失败" in device.status_message


def test_standard_device_auth_failure_is_reported(monkeypatch) -> None:
    """认证失败时设备在线但执行状态为错误，原因写进状态说明。"""
    client = FakeClient(
        error=StandardApiError("设备认证失败或无权限，请检查设备令牌", code=40101, http_status=401)
    )
    monkeypatch.setattr(
        device_status_service,
        "build_standard_client",
        lambda device_id: client,
    )
    device = _device()

    DeviceStatusService().refresh_device(device)

    assert device.connection_status == "online"
    assert device.execution_status == "error"
    assert "认证失败" in device.status_message
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_standard_device_status.py -q`
Expected: `6 failed`，都是 `device.connection_status == "online"` 或 `"offline"` 不成立：现在还没走到标准接口分支，设备被标成了 `unknown`。

- [ ] **Step 3: 改设备状态服务**

打开 `backend/app/services/device_status_service.py`。在 import 区 `from app.domain.device import DeviceResource` 的下一行加：

```python
from app.adapters.standard_api_client import StandardApiError
from app.adapters.standard_api_config import STANDARD_ADAPTER_TYPE, build_standard_client
```

在 `refresh_device` 里，把

```python
        if device.adapter_type == "smartaccess":
            return device
```

改成：

```python
        if device.adapter_type == "smartaccess":
            return device
        if device.adapter_type == STANDARD_ADAPTER_TYPE:
            self._refresh_standard_device(device)
            return device
```

在类的最后（`_build_success_message` 方法之后）加两个方法：

```python
    def _refresh_standard_device(self, device: DeviceResource) -> None:
        """按标准接口读取设备状态。

        Args:
            device: 待刷新设备。
        """
        spec = StatusProbeSpec(
            "standard.device_status",
            source="standard_api",
            timeout_seconds=self._standard_status_timeout(device.device_id),
        )
        try:
            client = build_standard_client(device.device_id)
            result = client.with_timeout(spec.timeout_seconds).get_device_status()
        except StandardApiError as exc:
            if exc.code in (40101, 40301):
                device.connection_status = "online"
                device.execution_status = "error"
                device.data_status = "unknown"
                device.status_sources = [spec.source, spec.capability_key]
                device.status_message = f"设备状态接口认证失败：{exc.message}"
            else:
                self._mark_offline(
                    device,
                    f"设备状态接口不可达：{exc.message}",
                    spec,
                )
            return
        self._mark_connected(device, result, spec)
        status = str(result.get("status") or "").upper()
        if status == "MAINTENANCE":
            device.maintenance_status = "maintenance"
        if status == "ERROR":
            device.execution_status = "error"

    @staticmethod
    def _standard_status_timeout(device_id: str) -> float:
        """读取标准设备的状态查询超时。

        Args:
            device_id: 设备标识。

        Returns:
            超时时间（秒），没配置时取默认的 1 秒。
        """
        item_config = get_settings().devices.items.get(device_id)
        if item_config is not None and item_config.status_timeout_seconds:
            return float(item_config.status_timeout_seconds)
        return DEFAULT_STATUS_TIMEOUT_SECONDS
```

- [ ] **Step 4: 运行测试，确认通过**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_standard_device_status.py -q`
Expected: `6 passed`

- [ ] **Step 5: 跑一遍全量测试**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest -q`
Expected: `220 passed`（185 加 Task 4 的 13 个、Task 5 的 8 个、Task 6 的 8 个、Task 7 的 6 个）。

- [ ] **Step 6: 提交**

```bash
cd E:/github_project/SpecLabOS && git add backend/app/services/device_status_service.py backend/tests/test_standard_device_status.py
git commit -m "设备监控支持读取标准接口设备状态" -m "- 标准接口设备改读 GET /device/status，映射空闲、运行中、维护与错误
- 连不上记离线，认证失败记在线但执行状态为错误"
```

---
### Task 8: 引擎改动（参数引用、运行时输入、等待、启动清理）

让画布保存下来的流程能正确执行：步骤参数可以引用前一步的结果，内置等待节点，服务重启后清理遗留的运行，运行记录带上模板信息。

**Files:**
- Create: `backend/app/domain/step_params.py`
- Modify: `backend/app/runners/workflow_runner.py`（import 区、`run_step`、新增 `_run_wait_step`）
- Modify: `backend/app/runners/workflow_dispatcher.py`（`_execute_run`）
- Modify: `backend/app/repositories/workflow_repository.py`（`create_run`、新增 `mark_interrupted_runs_failed`）
- Modify: `backend/app/domain/models.py`（`WorkflowRunRecord`）
- Modify: `backend/app/api/app_factory.py`（import 区、`_start_workflow_dispatcher`）
- Create: `backend/tests/test_step_params.py`
- Modify: `backend/tests/test_workflow_runner.py`（文件末尾追加三个用例）
- Create: `backend/tests/test_workflow_dispatcher.py`

**Interfaces:**
- Consumes: 无。
- Produces:
  - `app.domain.step_params`：`BUILTIN_WAIT_ACTION`（`"system.wait"`）、`RUNTIME_INPUT_PLACEHOLDER`（`"{input}"`）、`REFERENCE_PATTERN`、`StepParamReferenceError(ValueError)`、`resolve_step_params(value, previous_results) -> Any`、`collect_reference_step_ids(value) -> list[tuple[str, str]]`（步骤 ID 加引用原文）、`collect_malformed_references(value) -> list[str]`、`extract_runtime_input_keys(steps) -> list[str]`、`resolve_runtime_inputs(steps, runtime_inputs) -> list[dict]`（缺输入抛 `ValueError`）。
  - `WorkflowRunner.run_step(run_id, step, previous_results=None)`，第三个参数是 `{步骤ID: 结果}`。
  - `WorkflowRunRecord` 多两个字段 `template_id: str = ""`、`template_version: str = ""`；`WorkflowRepository.create_run(definition, template_id="", template_version="")`。
  - `WorkflowRepository.mark_interrupted_runs_failed() -> int`。

- [ ] **Step 1: 写参数引用与运行时输入的失败测试**

创建 `backend/tests/test_step_params.py`：

```python
"""步骤参数引用与运行时输入测试。"""

import pytest

from app.domain.step_params import (
    StepParamReferenceError,
    collect_malformed_references,
    collect_reference_step_ids,
    extract_runtime_input_keys,
    resolve_runtime_inputs,
    resolve_step_params,
)

RESULTS = {
    "step-1": {"task_id": 7, "result": {"items": [{"id": "a-1"}]}},
    "step-2": {"task_id": "T-2"},
}


def test_whole_reference_keeps_original_type() -> None:
    """整串就是一个引用时，结果沿用原值的类型。"""
    assert resolve_step_params("${step-1.task_id}", RESULTS) == 7


def test_embedded_reference_is_interpolated_as_text() -> None:
    """引用嵌在文本里时按文本拼接。"""
    assert resolve_step_params("T-${step-1.task_id}", RESULTS) == "T-7"


def test_reference_supports_nested_path_and_index() -> None:
    """字段路径支持多层与下标。"""
    assert resolve_step_params("${step-1.result.items[0].id}", RESULTS) == "a-1"


def test_reference_resolves_inside_nested_params() -> None:
    """嵌套在字典和列表里的引用也会被解析。"""
    params = {"a": ["${step-1.task_id}"], "b": {"c": "${step-1.task_id}", "d": 3}}

    resolved = resolve_step_params(params, RESULTS)

    assert resolved == {"a": [7], "b": {"c": 7, "d": 3}}


def test_reference_to_missing_step_fails() -> None:
    """引用的步骤不存在时给出原因。"""
    with pytest.raises(StepParamReferenceError) as exc_info:
        resolve_step_params("${step-9.task_id}", RESULTS)

    assert "step-9" in str(exc_info.value)
    assert "不存在" in str(exc_info.value)


def test_reference_to_missing_field_fails() -> None:
    """引用的字段在前序结果里没有时给出原因。"""
    with pytest.raises(StepParamReferenceError) as exc_info:
        resolve_step_params("${step-1.nothing}", RESULTS)

    assert "nothing" in str(exc_info.value)


def test_text_without_reference_is_untouched() -> None:
    """不是引用写法的文本原样保留。"""
    text = "浓度 5 ${not-a-ref {input}"

    assert resolve_step_params(text, RESULTS) == text


def test_collect_reference_step_ids_lists_targets() -> None:
    """列出参数里引用了哪些步骤。"""
    params = {"task_id": "${step-1.task_id}", "note": "见 ${step-2.name}", "n": 1}

    assert collect_reference_step_ids(params) == [
        ("step-1", "${step-1.task_id}"),
        ("step-2", "${step-2.name}"),
    ]


def test_collect_malformed_references_flags_bad_syntax() -> None:
    """写得不完整的引用被找出来，写对了的不算。"""
    params = {"a": "${step-1}", "b": "${step-1.task_id}", "c": "价格 $5 {input}"}

    assert collect_malformed_references(params) == ["${step-1}"]


def test_extract_runtime_input_keys_uses_step_and_param_path() -> None:
    """运行时输入的键由步骤 ID 加参数路径组成。"""
    steps = [
        {
            "step_id": "step-1",
            "params": {
                "task_type": "x",
                "params": {"sample_name": "样品 {input}", "scans": 3},
            },
        },
        {"step_id": "step-2", "params": {"items": [{"name": "{input}"}]}},
    ]

    assert extract_runtime_input_keys(steps) == [
        "step-1.params.params.sample_name",
        "step-2.params.items[0].name",
    ]


def test_resolve_runtime_inputs_replaces_placeholders() -> None:
    """用运行时输入替换占位符，不改原模板。"""
    steps = [{"step_id": "step-1", "params": {"sample_name": "样品 {input}"}}]

    resolved = resolve_runtime_inputs(steps, {"step-1.params.sample_name": "A-3"})

    assert resolved[0]["params"] == {"sample_name": "样品 A-3"}
    assert steps[0]["params"] == {"sample_name": "样品 {input}"}


def test_resolve_runtime_inputs_rejects_missing_values() -> None:
    """缺少运行时输入时列出缺的是哪一项。"""
    steps = [{"step_id": "step-1", "params": {"sample_name": "{input}"}}]

    with pytest.raises(ValueError) as exc_info:
        resolve_runtime_inputs(steps, {})

    assert "step-1.params.sample_name" in str(exc_info.value)
```

- [ ] **Step 2: 写运行器与调度器的失败测试**

创建 `backend/tests/test_workflow_dispatcher.py`：

```python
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
    assert failed["summary"]["reason"] == "interrupted_by_restart"
    assert failed["step_runs"][0]["status"] == "failed"
    assert repository.get_run(queued_id)["status"] == "queued"
    assert repository.mark_interrupted_runs_failed() == 0
```

打开 `backend/tests/test_workflow_runner.py`，在文件末尾追加：

```python

def test_run_step_resolves_param_references_from_previous_results() -> None:
    """验证步骤参数里的引用会用前序步骤的结果替换。"""
    runner, adapter_service = _build_runner(
        DeviceLockManager(),
        ExecutionResult(success=True, data={"result": "ok"}),
    )
    step = {
        "step_id": "step-2",
        "device_key": "nmr_2278",
        "action_key": "nmr.get_task_status",
        "params": {
            "batch_id": "${step-1.batch_id}",
            "note": "批次 ${step-1.batch_id}",
        },
    }

    status, _payload = runner.run_step("run-1", step, {"step-1": {"batch_id": 42}})

    assert status == StepRunStatus.SUCCESS
    assert adapter_service.params.config == {"batch_id": 42, "note": "批次 42"}
    assert adapter_service.params.step_id == "step-2"


def test_run_step_fails_when_reference_cannot_be_resolved() -> None:
    """验证引用解析不了时步骤失败并写明原因。"""
    runner, _adapter_service = _build_runner(
        DeviceLockManager(),
        ExecutionResult(success=True, data={"result": "ok"}),
    )
    step = {
        "step_id": "step-2",
        "device_key": "nmr_2278",
        "action_key": "nmr.get_task_status",
        "params": {"batch_id": "${step-9.batch_id}"},
    }

    status, payload = runner.run_step("run-1", step, {"step-1": {"batch_id": 42}})

    assert status == StepRunStatus.FAILED
    assert "step-9" in payload["error"]


def test_wait_step_sleeps_without_device_lock(monkeypatch) -> None:
    """验证等待步骤只计时，不占设备锁，也不走适配器。"""
    slept: list[float] = []
    monkeypatch.setattr("time.sleep", lambda seconds: slept.append(seconds))
    lock_manager = DeviceLockManager()
    runner, adapter_service = _build_runner(
        lock_manager,
        ExecutionResult(success=True, data={"result": "ok"}),
    )
    lock_manager.acquire("nmr_2278", "other-run")
    step = {
        "step_id": "step-1",
        "device_key": "nmr_2278",
        "action_key": "system.wait",
        "params": {"wait_seconds": 3},
    }

    status, payload = runner.run_step("run-1", step)

    assert status == StepRunStatus.SUCCESS
    assert payload == {"waited_seconds": 3.0}
    assert slept == [3.0]
    assert adapter_service.params is None
```

- [ ] **Step 3: 运行测试，确认失败**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_step_params.py tests/test_workflow_dispatcher.py tests/test_workflow_runner.py -q`
Expected: FAIL。`test_step_params.py` 报 `ModuleNotFoundError: No module named 'app.domain.step_params'`；另外两个文件里新增的用例失败，旧用例照常通过。

- [ ] **Step 4: 新建步骤参数模块**

创建 `backend/app/domain/step_params.py`：

```python
"""步骤参数里的引用与运行时输入。"""

import re
from typing import Any, Callable

# 内置的等待步骤，不对应任何设备能力
BUILTIN_WAIT_ACTION = "system.wait"
# 运行时输入占位符，下发时替换成用户填写的值
RUNTIME_INPUT_PLACEHOLDER = "{input}"

# 引用写法：${步骤ID.字段路径}，字段路径支持点号与下标
REFERENCE_PATTERN = re.compile(r"\$\{([A-Za-z0-9_\-]+)\.([A-Za-z0-9_\-\.\[\]]+)\}")
# 任何写成 ${…} 的内容，用来找出写法不对的引用
REFERENCE_LIKE_PATTERN = re.compile(r"\$\{[^}]*\}")
_PATH_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_\-]+|\[\d+\]")


class StepParamReferenceError(ValueError):
    """参数引用无法解析。"""


def resolve_step_params(value: Any, previous_results: dict[str, dict]) -> Any:
    """递归解析参数里的引用。

    整串就是一个引用时结果沿用原值的类型；引用嵌在更长的文本里时按文本拼接。

    Args:
        value: 参数值，可以是字典、列表或基本类型。
        previous_results: 前面已完成步骤的结果，键是步骤 ID。

    Returns:
        解析后的参数值。

    Raises:
        StepParamReferenceError: 引用的步骤或字段不存在。
    """
    if isinstance(value, str):
        return _resolve_string(value, previous_results)
    if isinstance(value, dict):
        return {
            key: resolve_step_params(item, previous_results)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [resolve_step_params(item, previous_results) for item in value]
    return value


def collect_reference_step_ids(value: Any) -> list[tuple[str, str]]:
    """列出参数里引用的步骤。

    Args:
        value: 参数值。

    Returns:
        元组列表，每项是（步骤 ID，引用原文）。
    """
    found: list[tuple[str, str]] = []

    def visit(text: str, _path: str) -> None:
        for match in REFERENCE_PATTERN.finditer(text):
            found.append((match.group(1), match.group(0)))

    _walk(value, "", visit)
    return found


def collect_malformed_references(value: Any) -> list[str]:
    """找出写法不完整的引用。

    Args:
        value: 参数值。

    Returns:
        不符合 ${步骤ID.字段路径} 写法的引用原文列表。
    """
    malformed: list[str] = []

    def visit(text: str, _path: str) -> None:
        for token in REFERENCE_LIKE_PATTERN.findall(text):
            if not REFERENCE_PATTERN.fullmatch(token):
                malformed.append(token)

    _walk(value, "", visit)
    return malformed


def extract_runtime_input_keys(steps: list[dict]) -> list[str]:
    """提取步骤参数里含运行时输入占位符的位置。

    Args:
        steps: 工作流步骤列表。

    Returns:
        键列表，每项形如 <步骤ID>.<参数路径>。
    """
    keys: list[str] = []
    for step in steps or []:
        step_id = str((step or {}).get("step_id") or "")
        _walk(
            (step or {}).get("params") or {},
            step_id,
            lambda text, path: keys.append(path)
            if RUNTIME_INPUT_PLACEHOLDER in text
            else None,
        )
    return keys


def resolve_runtime_inputs(
    steps: list[dict],
    runtime_inputs: dict[str, str] | None,
) -> list[dict]:
    """用运行时输入替换步骤参数里的占位符。

    Args:
        steps: 工作流步骤列表。
        runtime_inputs: 运行时输入，键是 extract_runtime_input_keys 给出的键。

    Returns:
        替换后的新步骤列表，原列表不被修改。

    Raises:
        ValueError: 有占位符没有对应的输入。
    """
    inputs = runtime_inputs or {}
    keys = extract_runtime_input_keys(steps)
    missing = [key for key in keys if not str(inputs.get(key) or "").strip()]
    if missing:
        raise ValueError("缺少运行时输入：" + "、".join(missing))
    resolved: list[dict] = []
    for step in steps or []:
        step_id = str((step or {}).get("step_id") or "")
        new_step = dict(step or {})
        new_step["params"] = _replace_inputs(
            (step or {}).get("params") or {},
            step_id,
            inputs,
        )
        resolved.append(new_step)
    return resolved


def _walk(value: Any, path: str, visit: Callable[[str, str], None]) -> None:
    """遍历参数里的每个字符串，连同它的路径一起交给回调。

    Args:
        value: 参数值。
        path: 当前位置对应的运行时输入键前缀。
        visit: 回调，入参是字符串与它的键。
    """
    if isinstance(value, str):
        visit(value, path)
    elif isinstance(value, dict):
        for key, item in value.items():
            _walk(item, f"{path}.{key}" if path else str(key), visit)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _walk(item, f"{path}[{index}]" if path else f"[{index}]", visit)


def _resolve_string(text: str, previous_results: dict[str, dict]) -> Any:
    """解析一个字符串里的引用。"""
    match = REFERENCE_PATTERN.fullmatch(text.strip())
    if match:
        return _lookup_result(match.group(1), match.group(2), previous_results, text)
    return REFERENCE_PATTERN.sub(
        lambda item: str(
            _lookup_result(item.group(1), item.group(2), previous_results, item.group(0))
        ),
        text,
    )


def _lookup_result(
    step_id: str,
    path: str,
    previous_results: dict[str, dict],
    source: str,
) -> Any:
    """取前序步骤结果里的某个字段。

    Args:
        step_id: 被引用的步骤 ID。
        path: 字段路径。
        previous_results: 前面已完成步骤的结果。
        source: 引用原文，用于错误说明。

    Returns:
        字段的值。

    Raises:
        StepParamReferenceError: 步骤不存在、没有结果，或字段不存在。
    """
    result = previous_results.get(step_id)
    if not isinstance(result, dict):
        raise StepParamReferenceError(
            f"参数引用 {source} 无法解析：步骤 {step_id} 不存在或尚未完成"
        )
    try:
        return _get_path(result, path)
    except (KeyError, IndexError, TypeError) as exc:
        raise StepParamReferenceError(
            f"参数引用 {source} 无法解析：步骤 {step_id} 的结果里没有 {path}"
        ) from exc


def _get_path(data: Any, path: str) -> Any:
    """按点号与下标取值。

    Args:
        data: 被取值的数据。
        path: 字段路径，如 result.items[0].id。

    Returns:
        取到的值。

    Raises:
        KeyError: 字段不存在。
        IndexError: 下标越界。
        TypeError: 路径与数据形状对不上。
    """
    current = data
    for token in _PATH_TOKEN_PATTERN.findall(path):
        if token.startswith("["):
            if not isinstance(current, list):
                raise TypeError("路径里用了下标，但取到的不是列表")
            current = current[int(token[1:-1])]
        else:
            if not isinstance(current, dict) or token not in current:
                raise KeyError(token)
            current = current[token]
    return current


def _replace_inputs(
    value: Any,
    path: str,
    runtime_inputs: dict[str, str],
) -> Any:
    """递归替换参数里的运行时输入占位符。"""
    if isinstance(value, str):
        if RUNTIME_INPUT_PLACEHOLDER not in value:
            return value
        return value.replace(
            RUNTIME_INPUT_PLACEHOLDER,
            str(runtime_inputs.get(path, "")),
        )
    if isinstance(value, dict):
        return {
            key: _replace_inputs(item, f"{path}.{key}" if path else str(key), runtime_inputs)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [
            _replace_inputs(item, f"{path}[{index}]" if path else f"[{index}]", runtime_inputs)
            for index, item in enumerate(value)
        ]
    return value
```

- [ ] **Step 5: 改运行记录与仓储**

打开 `backend/app/domain/models.py`，把 `WorkflowRunRecord` 改成：

```python
class WorkflowRunRecord(BaseModel):
    """工作流运行记录。"""

    run_id: str
    workflow_id: str
    workflow_name: str
    status: WorkflowRunStatus
    current_step_index: int
    total_steps: int
    step_runs: list[WorkflowStepRunRecord] = Field(default_factory=list)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime
    created_by: str
    trigger_source: str = "manual"
    # 所属的工作流模板；即编即跑的运行没有
    template_id: str = ""
    template_version: str = ""
    summary: dict = Field(default_factory=dict)

    @staticmethod
    def from_definition(
        definition: WorkflowDefinitionRecord,
        template_id: str = "",
        template_version: str = "",
    ) -> "WorkflowRunRecord":
        """根据工作流定义构造初始运行记录。

        Args:
            definition: 已持久化的工作流定义。
            template_id: 所属模板 ID，即编即跑时为空。
            template_version: 所属模板版本。

        Returns:
            初始状态的工作流运行记录。
        """
        step_runs = [
            WorkflowStepRunRecord(
                step_id=step.step_id,
                device_key=step.device_key,
                action_key=step.action_key,
                display_name=step.display_name,
                params=step.params,
                confirm_params=step.confirm_params,
            )
            for step in definition.steps
        ]
        return WorkflowRunRecord(
            run_id=str(uuid4()),
            workflow_id=definition.workflow_id,
            workflow_name=definition.name,
            status=WorkflowRunStatus.PENDING,
            current_step_index=0,
            total_steps=len(definition.steps),
            step_runs=step_runs,
            created_at=datetime.now(timezone.utc),
            created_by=definition.created_by,
            trigger_source=definition.source,
            template_id=template_id,
            template_version=template_version,
            summary={},
        )
```

打开 `backend/app/repositories/workflow_repository.py`，把 `create_run` 改成：

```python
    def create_run(
        self,
        definition: WorkflowDefinitionRecord,
        template_id: str = "",
        template_version: str = "",
    ) -> WorkflowRunRecord:
        """根据工作流定义创建运行记录。

        Args:
            definition: 已持久化的工作流定义。
            template_id: 所属模板 ID。
            template_version: 所属模板版本。

        Returns:
            新建的工作流运行记录。
        """
        run = WorkflowRunRecord.from_definition(
            definition,
            template_id=template_id,
            template_version=template_version,
        )
        self._runs.insert_one(run.model_dump(mode="python"))
        return run
```

在类的最后（`mark_run_failed` 之后）加：

```python
    def mark_interrupted_runs_failed(self) -> int:
        """把上次服务遗留的运行中任务标为失败。

        服务是单进程部署，重启后这些任务没有线程在推进，留着只会永远停在运行中。
        排队中的任务不受影响，会由调度器重新执行。

        Returns:
            被标记的运行数量。
        """
        interrupted = list(
            self._runs.find({"status": WorkflowRunStatus.RUNNING.value})
        )
        finished_at = datetime.now(timezone.utc)
        now_text = datetime.now().strftime("%Y-%m-%d %H:%M")
        for run in interrupted:
            updates: dict = {
                "status": WorkflowRunStatus.FAILED.value,
                "finished_at": finished_at,
                "summary": {
                    "error": "服务重启，运行被中断",
                    "reason": "interrupted_by_restart",
                },
            }
            for index, step in enumerate(run.get("step_runs", [])):
                if step.get("status") == StepRunStatus.RUNNING.value:
                    updates[f"step_runs.{index}.status"] = StepRunStatus.FAILED.value
                    updates[f"step_runs.{index}.finished_at"] = now_text
            self._runs.update_one({"run_id": run["run_id"]}, {"$set": updates})
        return len(interrupted)
```

- [ ] **Step 6: 改运行器**

打开 `backend/app/runners/workflow_runner.py`。在 import 区把

```python
from app.domain.enums import StepRunStatus
from app.domain.run_event import RunEventType
```

改成：

```python
import time

from app.domain.enums import StepRunStatus
from app.domain.run_event import RunEventType
from app.domain.step_params import (
    BUILTIN_WAIT_ACTION,
    StepParamReferenceError,
    resolve_step_params,
)
```

在 `logger = logging.getLogger(__name__)` 的下一行加：

```python

# 内置等待步骤一次最多等多久
MAX_WAIT_SECONDS = 86400
```

把 `run_step` 整个方法替换成：

```python
    def run_step(
        self,
        run_id: str,
        step: dict[str, Any],
        previous_results: dict[str, dict] | None = None,
    ) -> tuple[StepRunStatus, dict[str, Any]]:
        """执行单个工作流步骤。

        Args:
            run_id: 工作流运行标识。
            step: 工作流步骤定义。
            previous_results: 前面已完成步骤的结果，键是步骤 ID，用来解析参数引用。

        Returns:
            步骤执行状态与执行结果。
        """
        device_key = step["device_key"]
        action_key = step["action_key"]
        step_id = step["step_id"]

        if action_key == BUILTIN_WAIT_ACTION:
            return self._run_wait_step(run_id, step_id, step.get("params", {}))

        if not self._lock_manager.acquire(device_key, run_id):
            self._emit(
                run_id,
                RunEventType.STEP_FAILED,
                step_key=step_id,
                device_id=device_key,
                message=f"设备 {device_key} 锁获取失败",
            )
            return StepRunStatus.WAITING_DEVICE, {}

        try:
            self._emit(
                run_id,
                RunEventType.STEP_STARTED,
                step_key=step_id,
                device_id=device_key,
                message=f"开始执行 {action_key}",
            )
            try:
                params = resolve_step_params(step.get("params", {}), previous_results or {})
            except StepParamReferenceError as exc:
                payload = {"error": str(exc)}
                self._emit(
                    run_id,
                    RunEventType.STEP_FAILED,
                    step_key=step_id,
                    device_id=device_key,
                    payload=payload,
                    message=f"步骤 {action_key} 的参数引用无法解析",
                )
                return StepRunStatus.FAILED, payload
            result = asyncio.run(self._adapter_service.execute(
                ExecutionParams(
                    run_id=run_id,
                    device_id=device_key,
                    capability_key=action_key,
                    config=params,
                    confirm_params=step.get("confirm_params", {}),
                    step_id=step_id,
                )
            ))
            if result.success:
                self._emit(
                    run_id,
                    RunEventType.STEP_COMPLETED,
                    step_key=step_id,
                    device_id=device_key,
                    payload=result.data,
                    message=f"步骤 {action_key} 执行成功",
                )
                return StepRunStatus.SUCCESS, result.data

            payload = {"error": result.error or "执行失败"}
            self._emit(
                run_id,
                RunEventType.STEP_FAILED,
                step_key=step_id,
                device_id=device_key,
                payload=payload,
                message=f"步骤 {action_key} 执行失败: {payload['error']}",
            )
            return StepRunStatus.FAILED, payload
        except Exception as exc:  # noqa: BLE001
            payload = {"error": str(exc), "error_type": exc.__class__.__name__}
            self._emit(
                run_id,
                RunEventType.STEP_FAILED,
                step_key=step_id,
                device_id=device_key,
                payload=payload,
                message=f"步骤 {action_key} 异常: {exc}",
            )
            return StepRunStatus.FAILED, payload
        finally:
            self._lock_manager.release(device_key, run_id)
```

在 `_emit` 之前加：

```python
    def _run_wait_step(
        self,
        run_id: str,
        step_id: str,
        params: dict[str, Any],
    ) -> tuple[StepRunStatus, dict[str, Any]]:
        """执行内置的等待步骤：只计时，不占设备锁，也不走适配器。

        Args:
            run_id: 工作流运行标识。
            step_id: 步骤标识。
            params: 步骤参数，wait_seconds 是等待时长。

        Returns:
            成功状态与实际等待的秒数。
        """
        try:
            wait_seconds = float(params.get("wait_seconds") or 0)
        except (TypeError, ValueError):
            wait_seconds = 0.0
        wait_seconds = min(wait_seconds, MAX_WAIT_SECONDS)
        self._emit(
            run_id,
            RunEventType.STEP_STARTED,
            step_key=step_id,
            message=f"等待 {wait_seconds} 秒",
        )
        if wait_seconds > 0:
            time.sleep(wait_seconds)
        self._emit(
            run_id,
            RunEventType.STEP_COMPLETED,
            step_key=step_id,
            payload={"waited_seconds": wait_seconds},
        )
        return StepRunStatus.SUCCESS, {"waited_seconds": wait_seconds}
```

- [ ] **Step 7: 改调度器**

打开 `backend/app/runners/workflow_dispatcher.py`，把 `_execute_run` 整个方法替换成：

```python
    def _execute_run(self, run_id: str) -> None:
        """执行单个工作流的全部步骤。

        Args:
            run_id: 工作流运行标识。
        """
        device_key = ""
        try:
            run = self._workflow_repository.get_run(run_id)
            if run is None:
                return

            step_runs = run.get("step_runs", [])
            if not step_runs:
                self._workflow_repository.mark_run_success(run_id)
                return

            device_key = step_runs[0]["device_key"]
            if not self._lock_manager.acquire(device_key, run_id):
                self._workflow_repository.mark_run_queued(run_id)
                return

            self._workflow_repository.mark_run_started(run_id)
            total_steps = len(step_runs)
            # 前面已完成步骤的结果，供后面的步骤用 ${步骤ID.字段} 引用
            results: dict[str, dict] = {
                str(step.get("step_id")): step["result"]
                for step in step_runs
                if step.get("status") == StepRunStatus.SUCCESS.value
                and isinstance(step.get("result"), dict)
            }
            for index, step in enumerate(step_runs):
                self._workflow_repository.mark_step_running(
                    run_id=run_id,
                    step_index=index,
                    current_step_index=index + 1,
                )
                status, payload = self._workflow_runner.run_step(run_id, step, results)
                if status == StepRunStatus.SUCCESS:
                    self._workflow_repository.mark_step_success(
                        run_id=run_id,
                        step_index=index,
                        payload=payload,
                    )
                    results[str(step.get("step_id"))] = payload
                    continue

                if status == StepRunStatus.WAITING_DEVICE:
                    self._workflow_repository.mark_step_pending(run_id, index)
                    self._workflow_repository.mark_run_queued(run_id)
                    return

                self._workflow_repository.mark_step_failed(
                    run_id=run_id,
                    step_index=index,
                    payload=payload,
                )
                self._workflow_repository.mark_run_failed(run_id, payload)
                return

            self._workflow_repository.mark_run_success(
                run_id=run_id,
                summary={"completed_steps": total_steps},
            )
        except Exception as exc:  # noqa: BLE001
            self._workflow_repository.mark_run_failed(
                run_id,
                summary={
                    "error": str(exc),
                    "error_type": exc.__class__.__name__,
                    "traceback": format_exc(),
                },
            )
        finally:
            if device_key:
                self._lock_manager.release(device_key, run_id)
            with self._guard:
                self._active_runs.discard(run_id)
```

- [ ] **Step 8: 启动时清理遗留运行**

打开 `backend/app/api/app_factory.py`。在 import 区把

```python
from app.runtime import (
    get_smartaccess_node_sweeper,
    get_smartaccess_run_sweeper,
    get_workflow_dispatcher,
)
```

改成：

```python
from app.runtime import (
    get_smartaccess_node_sweeper,
    get_smartaccess_run_sweeper,
    get_workflow_dispatcher,
    get_workflow_repository,
)
```

把 `_start_workflow_dispatcher` 改成：

```python
    @application.on_event("startup")
    def _start_workflow_dispatcher() -> None:
        """清理上次遗留的运行中任务，再启动工作流后台调度器。"""
        get_workflow_repository().mark_interrupted_runs_failed()
        get_workflow_dispatcher().start()
```

- [ ] **Step 9: 运行测试，确认通过**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_step_params.py tests/test_workflow_dispatcher.py tests/test_workflow_runner.py tests/test_workflow_service.py tests/test_workflow_routes.py -q`
Expected: 全部通过。

- [ ] **Step 10: 跑一遍全量测试**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest -q`
Expected: `238 passed`（220 加本任务的 18 个）。

- [ ] **Step 11: 提交**

```bash
cd E:/github_project/SpecLabOS && git add backend/app/domain/step_params.py backend/app/domain/models.py backend/app/runners/workflow_runner.py backend/app/runners/workflow_dispatcher.py backend/app/repositories/workflow_repository.py backend/app/api/app_factory.py backend/tests/test_step_params.py backend/tests/test_workflow_dispatcher.py backend/tests/test_workflow_runner.py
git commit -m "工作流引擎支持参数引用、等待步骤与启动清理" -m "- 步骤参数可用 ${步骤ID.字段} 引用前序步骤的结果，运行时输入按 {input} 占位符替换
- 新增内置等待步骤，不占设备锁
- 服务启动时把上次遗留的运行中任务标为失败，运行记录带上所属模板"
```

---

### Task 9: 工作流模板仓储与画布 Schema

画布和模板的数据形状，以及模板的存取。记录按"模板 ID 加版本"唯一，与 SmartAccess 模板同构。

**Files:**
- Create: `backend/app/schemas/workflow_canvas.py`
- Create: `backend/app/repositories/workflow_template_repository.py`
- Create: `backend/tests/test_workflow_template_repository.py`

**Interfaces:**
- Consumes: 无。
- Produces:
  - `app.schemas.workflow_canvas`：`DeviceCanvasGraph`（`format` 固定 `device-canvas/v1`，`device_key`，`nodes`，`edges`）、`DeviceCanvasNode`（`id`、`type`、`position`、`data`）、`DeviceCanvasEdge`、`DeviceCanvasIssue`（`node_id`、`field`、`message`）、`DeviceCanvasValidationResponse`（`ok`、`issues`）、`DeviceCanvasValidateRequest`、`DeviceCanvasSaveRequest`、`WorkflowTemplateItem`、`WorkflowTemplateListResponse`、`WorkflowTemplateDetailResponse`、`WorkflowRunCreateRequest`、`WorkflowRunCreateResponse`。
  - `WorkflowTemplateRepository(database)`：`.insert(record) -> dict`（同版本已存在抛 `WorkflowTemplateVersionExists`）、`.get(template_id, template_version) -> dict | None`、`.list(keyword=None, device_key=None) -> list[dict]`、`.delete(template_id, template_version) -> bool`。返回的记录都不带 `_id`。

- [ ] **Step 1: 写失败的测试**

创建 `backend/tests/test_workflow_template_repository.py`：

```python
"""工作流模板仓储测试。"""

import pytest

from app.repositories.workflow_template_repository import (
    WorkflowTemplateRepository,
    WorkflowTemplateVersionExists,
)


def _record(version: str = "1.0.0", **overrides) -> dict:
    """构造一条模板记录。

    Args:
        version: 模板版本。
        **overrides: 覆盖的字段。

    Returns:
        模板记录字典。
    """
    record = {
        "template_id": "tpl_demo",
        "template_version": version,
        "name": "演示流程",
        "device_key": "nmr_2278",
        "access_type": "api",
        "source": "web",
        "status": "published",
        "workflow": {"steps": [{"step_id": "step-1"}]},
        "published_at": "2026-12-11T00:00:00+00:00",
    }
    record.update(overrides)
    return record


def test_insert_and_get(fake_database) -> None:
    """存进去的记录能按模板 ID 加版本取回，且不带 _id。"""
    repository = WorkflowTemplateRepository(fake_database)

    repository.insert(_record())
    stored = repository.get("tpl_demo", "1.0.0")

    assert stored is not None
    assert stored["name"] == "演示流程"
    assert "_id" not in stored
    assert repository.get("tpl_demo", "2.0.0") is None


def test_insert_rejects_duplicate_version(fake_database) -> None:
    """同一模板 ID 加版本不能存两次，原有记录不被覆盖。"""
    repository = WorkflowTemplateRepository(fake_database)
    repository.insert(_record())

    with pytest.raises(WorkflowTemplateVersionExists):
        repository.insert(_record(name="另一个"))

    assert repository.get("tpl_demo", "1.0.0")["name"] == "演示流程"


def test_list_filters_by_keyword_and_device(fake_database) -> None:
    """列表按发布时间倒序，可按设备和关键字过滤。"""
    repository = WorkflowTemplateRepository(fake_database)
    repository.insert(_record("1.0.0", name="GPC 流程", device_key="gpc_2278", published_at="2026-12-11T01:00:00+00:00"))
    repository.insert(_record("1.1.0", name="GPC 流程", device_key="gpc_2278", published_at="2026-12-11T02:00:00+00:00"))
    repository.insert(_record("1.0.0", template_id="tpl_nmr", name="NMR 流程", device_key="nmr_2278", published_at="2026-12-11T03:00:00+00:00"))

    gpc = repository.list(device_key="gpc_2278")
    assert [item["template_version"] for item in gpc] == ["1.1.0", "1.0.0"]

    searched = repository.list(keyword="nmr")
    assert [item["template_id"] for item in searched] == ["tpl_nmr"]

    assert repository.list(keyword="不存在的名字") == []


def test_delete_removes_only_matching_version(fake_database) -> None:
    """删除只影响指定的版本。"""
    repository = WorkflowTemplateRepository(fake_database)
    repository.insert(_record("1.0.0"))
    repository.insert(_record("1.1.0"))

    assert repository.delete("tpl_demo", "1.0.0") is True
    assert repository.delete("tpl_demo", "1.0.0") is False
    assert repository.get("tpl_demo", "1.1.0") is not None
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_workflow_template_repository.py -q`
Expected: FAIL，错误是 `ModuleNotFoundError: No module named 'app.repositories.workflow_template_repository'`

- [ ] **Step 3: 新建画布与模板的 Schema**

创建 `backend/app/schemas/workflow_canvas.py`：

```python
"""API 设备画布与工作流模板 Schema。"""

from typing import Any, Literal

from pydantic import BaseModel, Field

CANVAS_FORMAT = "device-canvas/v1"

CanvasNodeType = Literal["start", "end", "capability", "wait"]


class CanvasPosition(BaseModel):
    """画布节点坐标（画布像素）。"""

    x: float = 0
    y: float = 0


class DeviceCanvasNode(BaseModel):
    """画布节点；能力节点与等待节点带 data，起止节点不带。"""

    id: str = Field(min_length=1)
    type: CanvasNodeType
    position: CanvasPosition = Field(default_factory=CanvasPosition)
    data: dict[str, Any] = Field(default_factory=dict)


class DeviceCanvasEdge(BaseModel):
    """画布连线。"""

    id: str = ""
    source: str = Field(min_length=1)
    target: str = Field(min_length=1)


class DeviceCanvasGraph(BaseModel):
    """API 设备画布 JSON 的持久化形状。"""

    format: Literal["device-canvas/v1"] = CANVAS_FORMAT
    device_key: str = ""
    nodes: list[DeviceCanvasNode] = Field(default_factory=list)
    edges: list[DeviceCanvasEdge] = Field(default_factory=list)


class DeviceCanvasIssue(BaseModel):
    """一条校验问题。"""

    node_id: str = ""
    field: str = ""
    message: str


class DeviceCanvasValidationResponse(BaseModel):
    """画布校验结果。"""

    ok: bool
    issues: list[DeviceCanvasIssue] = Field(default_factory=list)


class DeviceCanvasValidateRequest(BaseModel):
    """画布校验请求。"""

    device_key: str = Field(min_length=1)
    graph: DeviceCanvasGraph


class DeviceCanvasSaveRequest(BaseModel):
    """画布保存请求。"""

    template_id: str = Field(min_length=1)
    template_version: str = Field(min_length=1)
    device_key: str = Field(min_length=1)
    name: str = ""
    remark: str = ""
    graph: DeviceCanvasGraph


class WorkflowTemplateItem(BaseModel):
    """工作流模板列表项，API 模板与 SmartAccess 模板共用。"""

    access_type: str = "api"
    source: str = "web"
    template_id: str
    template_version: str
    name: str = ""
    device_key: str = ""
    source_device_id: str = ""
    step_count: int = 0
    status: str = "published"
    stale: bool = False
    remark: str = ""
    published_by: str = ""
    published_at: str = ""


class WorkflowTemplateListResponse(BaseModel):
    """工作流模板列表响应。"""

    items: list[WorkflowTemplateItem] = Field(default_factory=list)


class WorkflowTemplateDetailResponse(WorkflowTemplateItem):
    """API 模板详情。"""

    description: str = ""
    workflow: dict[str, Any] = Field(default_factory=dict)
    layout: dict[str, Any] | None = None
    runtime_input_keys: list[str] = Field(default_factory=list)


class WorkflowRunCreateRequest(BaseModel):
    """基于模板创建运行的请求。"""

    template_id: str = Field(min_length=1)
    template_version: str = Field(min_length=1)
    runtime_inputs: dict[str, str] = Field(default_factory=dict)


class WorkflowRunCreateResponse(BaseModel):
    """基于模板创建运行的响应。"""

    run_id: str
    status: str = "queued"
```

- [ ] **Step 4: 新建模板仓储**

创建 `backend/app/repositories/workflow_template_repository.py`：

```python
"""工作流模板仓储。"""


class WorkflowTemplateVersionExists(Exception):
    """同一模板 ID 与版本的记录已存在。"""


class WorkflowTemplateRepository:
    """API 设备画布保存的工作流模板仓储，记录按模板 ID 加版本唯一。"""

    COLLECTION = "workflow_templates"

    def __init__(self, database) -> None:
        """初始化仓储。

        Args:
            database: MongoDB 数据库实例。
        """
        self._templates = database[self.COLLECTION]
        self._templates.create_index(
            [("template_id", 1), ("template_version", 1)],
            unique=True,
        )

    def insert(self, record: dict) -> dict:
        """写入一条模板记录。

        Args:
            record: 模板记录。

        Returns:
            入库后的模板记录。

        Raises:
            WorkflowTemplateVersionExists: 同一模板 ID 加版本已存在。
        """
        if self.get(record["template_id"], record["template_version"]) is not None:
            raise WorkflowTemplateVersionExists(
                f"{record['template_id']}@{record['template_version']} 已存在"
            )
        self._templates.insert_one(dict(record))
        return dict(record)

    def get(self, template_id: str, template_version: str) -> dict | None:
        """读取指定模板版本。

        Args:
            template_id: 模板 ID。
            template_version: 模板版本。

        Returns:
            模板记录；不存在时为 None。
        """
        return self._strip(
            self._templates.find_one(
                {
                    "template_id": template_id,
                    "template_version": template_version,
                }
            )
        )

    def list(self, keyword: str | None = None, device_key: str | None = None) -> list[dict]:
        """按发布时间倒序查询模板。

        Args:
            keyword: 模糊匹配模板 ID、版本与名称。
            device_key: 按目标设备过滤。

        Returns:
            模板记录列表。
        """
        query: dict = {}
        if device_key:
            query["device_key"] = device_key
        records = [
            self._strip(item)
            for item in self._templates.find(query).sort("published_at", -1)
        ]
        if keyword:
            needle = keyword.lower()
            records = [
                item
                for item in records
                if needle
                in " ".join(
                    str(item.get(field) or "")
                    for field in ("template_id", "template_version", "name")
                ).lower()
            ]
        return records

    def delete(self, template_id: str, template_version: str) -> bool:
        """删除指定模板版本。

        Args:
            template_id: 模板 ID。
            template_version: 模板版本。

        Returns:
            是否删除了记录。
        """
        result = self._templates.delete_one(
            {
                "template_id": template_id,
                "template_version": template_version,
            }
        )
        return result.deleted_count > 0

    @staticmethod
    def _strip(document: dict | None) -> dict | None:
        """去掉 Mongo 的内部主键。

        Args:
            document: Mongo 文档。

        Returns:
            不带 _id 的字典；入参为 None 时返回 None。
        """
        if document is None:
            return None
        item = dict(document)
        item.pop("_id", None)
        return item
```

- [ ] **Step 5: 运行测试，确认通过**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_workflow_template_repository.py -q`
Expected: `4 passed`

- [ ] **Step 6: 提交**

```bash
cd E:/github_project/SpecLabOS && git add backend/app/schemas/workflow_canvas.py backend/app/repositories/workflow_template_repository.py backend/tests/test_workflow_template_repository.py
git commit -m "新增工作流模板仓储与画布 Schema" -m "- 画布格式 device-canvas/v1，结构与 SmartAccess 画布一致，节点自带设备标识
- 模板记录按模板 ID 加版本唯一，不覆盖旧版本"
```

---

### Task 10: 画布服务（校验、转换、保存）

**Files:**
- Create: `backend/app/services/template_identity.py`
- Create: `backend/app/services/workflow_canvas_service.py`
- Modify: `backend/requirements.txt`
- Create: `backend/tests/test_workflow_canvas_service.py`

**Interfaces:**
- Consumes: Task 1 的 `chain_order`、`CanvasChainError`；Task 6 的 `build_device_catalog`、`is_stale_template`；Task 8 的 `step_params`；Task 9 的 Schema 与仓储。
- Produces:
  - `app.services.template_identity.validate_template_identity(template_id, template_version) -> str`（合法返回空串）、`next_version(version) -> str`。
  - `app.services.workflow_canvas_service.graph_to_workflow(graph, *, template_id, author) -> dict`、`validate_graph(graph, catalog) -> DeviceCanvasValidationResponse`。
  - `WorkflowCanvasService(template_repository, catalog_builder=build_device_catalog)`：`.validate(device_key, graph)`、`.save(payload, author) -> dict`、`.get_template(template_id, template_version) -> dict | None`、`.list_templates(keyword=None, device_key=None) -> list[dict]`、`.delete_template(template_id, template_version) -> bool`、`.assert_dispatchable(template)`（设备没了抛 404，能力变了抛 409）。
  - `get_template` 与 `save` 返回的记录多两个字段：`runtime_input_keys`（运行时输入的键列表）、`stale`。
  - 依赖 `jsonschema==4.26.0`。

- [ ] **Step 1: 安装依赖并写进依赖清单**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pip install jsonschema==4.26.0`
Expected: 最后一行是 `Successfully installed jsonschema-4.26.0 ...`（可能连带安装它依赖的 `attrs`、`jsonschema-specifications`、`referencing`、`rpds-py`）。

打开 `backend/requirements.txt`，在 `python-multipart==0.0.32` 的下一行加：

```text
jsonschema==4.26.0
```

- [ ] **Step 2: 写失败的测试**

创建 `backend/tests/test_workflow_canvas_service.py`：

```python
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
    """构造画布节点。"""
    node = {"id": node_id, "type": node_type, "position": {"x": 0, "y": 0}}
    if data:
        node["data"] = data
    return node


def _graph(device_key: str, nodes: list[dict], edges: list[dict]) -> DeviceCanvasGraph:
    """构造画布。"""
    return DeviceCanvasGraph.model_validate(
        {"device_key": device_key, "nodes": nodes, "edges": edges}
    )


def _legacy_graph(**overrides) -> DeviceCanvasGraph:
    """构造历史设备画布：启动后等待 5 秒。"""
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
    """构造标准设备画布：下发采集任务后用引用查询状态。"""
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
    """构造使用固定能力目录的服务。"""
    source = CATALOGS if catalogs is None else catalogs
    return WorkflowCanvasService(
        WorkflowTemplateRepository(fake_database),
        catalog_builder=lambda key: copy.deepcopy(source.get(key)),
    )


def _payload(graph: DeviceCanvasGraph, template_id: str = "tpl_demo", version: str = "1.0.0", name: str = "演示流程") -> DeviceCanvasSaveRequest:
    """构造保存请求。"""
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
```

- [ ] **Step 3: 运行测试，确认失败**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_workflow_canvas_service.py -q`
Expected: FAIL，错误是 `ModuleNotFoundError: No module named 'app.services.workflow_canvas_service'`

- [ ] **Step 4: 新建模板标识规则**

创建 `backend/app/services/template_identity.py`：

```python
"""模板标识规则与版本递增。

SmartAccess 画布服务里有一份同样的规则；两套模板合并时再收拢到一起，
这里先供工作流模板使用。
"""

import re

TEMPLATE_ID_PATTERN = re.compile(r"^[\w\-]{2,64}$")
TEMPLATE_VERSION_PATTERN = re.compile(r"^[A-Za-z0-9_.\-]{1,32}$")
RESERVED_TEMPLATE_IDS = frozenset({"new"})


def validate_template_identity(template_id: str, template_version: str) -> str:
    """校验模板 ID 与版本。

    Args:
        template_id: 模板 ID。
        template_version: 模板版本。

    Returns:
        不合法时返回中文说明；合法时返回空串。
    """
    if not TEMPLATE_ID_PATTERN.fullmatch(template_id) or template_id in RESERVED_TEMPLATE_IDS:
        return "模板 ID 只能为中文、字母、数字、-、_，长度 2 到 64，且不能是保留字 new"
    if (
        not TEMPLATE_VERSION_PATTERN.fullmatch(template_version)
        or template_version in {".", ".."}
        or template_version.endswith(".")
    ):
        return "模板版本只能为字母、数字、.、-、_，长度 1 到 32，且不能是 . 或 ..、不能以 . 结尾"
    return ""


def next_version(version: str) -> str:
    """计算建议的下一个版本。

    Args:
        version: 当前版本。

    Returns:
        三段数字版本升补丁号；其余在末尾追加 .1。
    """
    parts = version.split(".")
    if len(parts) == 3 and all(part.isdigit() for part in parts):
        parts[2] = str(int(parts[2]) + 1)
        return ".".join(parts)
    return f"{version}.1"
```

- [ ] **Step 5: 实现画布服务**

创建 `backend/app/services/workflow_canvas_service.py`：

```python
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
```

- [ ] **Step 6: 运行测试，确认通过**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_workflow_canvas_service.py -q`
Expected: `26 passed`

- [ ] **Step 7: 提交**

```bash
cd E:/github_project/SpecLabOS && git add backend/requirements.txt backend/app/services/template_identity.py backend/app/services/workflow_canvas_service.py backend/tests/test_workflow_canvas_service.py
git commit -m "新增 API 设备画布的校验、转换与保存" -m "- 单链、动作是否仍在能力目录、必填参数、参数引用与数值范围逐项校验
- 标准设备的任务节点按任务类型的参数定义做完整校验，依赖 jsonschema
- 下发前按设备当前的能力目录复核，能力变了就拦下"
```

---
### Task 11: 画布、模板与下发接口

**Files:**
- Create: `backend/app/api/routes/workflow_canvas.py`
- Create: `backend/app/api/routes/workflow_templates.py`
- Modify: `backend/app/services/workflow_service.py`（整个文件重写）
- Modify: `backend/app/api/routes/workflows.py`（import 区、新增创建运行接口、运行列表项）
- Modify: `backend/app/schemas/workflow.py`（`WorkflowRunItem`）
- Modify: `backend/app/services/smartaccess_service.py`（`list_runs`）
- Modify: `backend/app/runtime.py`（import 区与新增装配函数）
- Modify: `backend/app/api/app_factory.py`（挂载路由）
- Create: `backend/tests/test_workflow_template_routes.py`

**Interfaces:**
- Consumes: Task 10 的 `WorkflowCanvasService`；Task 8 的 `resolve_runtime_inputs`；Task 9 的 `WorkflowRunCreateRequest`、`WorkflowRunCreateResponse`。
- Produces:
  - `POST /api/workflow-canvas/validate`、`POST /api/workflow-canvas/save`。
  - `GET /api/workflow-templates?keyword=&access_type=&source=`：统一列表，每条带 `access_type`（`api` 或 `smartaccess`）和 `source`，按发布时间倒序。`GET`、`DELETE /api/workflow-templates/{template_id}/versions/{template_version}` 只针对 API 模板。
  - `POST /api/workflow-runs`，请求体 `{template_id, template_version, runtime_inputs}`，返回 `{run_id, status}`。模板不存在 404，运行时输入缺失 400，能力已变化 409。
  - `GET /api/workflow-runs` 的每一项多两个字段 `template_id`、`template_version`（两种来源都有）。
  - `WorkflowService.submit_definition(payload, template_id="", template_version="")`、`WorkflowService.create_run_from_template(template, runtime_inputs, created_by="web") -> (definition, run)`。
  - `app.runtime.get_workflow_template_repository()`、`get_workflow_canvas_service()`。

- [ ] **Step 1: 写失败的测试**

创建 `backend/tests/test_workflow_template_routes.py`：

```python
"""工作流模板、画布与下发接口测试。"""

import copy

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


def _save(client: TestClient, template_id: str = "tpl_demo", version: str = "1.0.0", params=None):
    """保存一个模板。"""
    return client.post(
        "/api/workflow-canvas/save",
        json={
            "template_id": template_id,
            "template_version": version,
            "device_key": "dev-1",
            "name": "演示流程",
            "graph": _graph(**({"batch_id": 1} if params is None else params)),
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
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_workflow_template_routes.py -q`
Expected: FAIL，收集阶段就报 `ImportError: cannot import name 'workflow_canvas'`，因为路由模块还没有。

- [ ] **Step 3: 重写工作流服务**

把 `backend/app/services/workflow_service.py` 整个文件替换成：

```python
"""工作流服务。"""

from app.domain.enums import WorkflowRunStatus
from app.domain.models import (
    WorkflowDefinitionCreate,
    WorkflowDefinitionRecord,
    WorkflowStepDefinition,
    WorkflowRunRecord,
)
from app.domain.step_params import resolve_runtime_inputs
from app.repositories.workflow_repository import WorkflowRepository


class WorkflowService:
    """封装工作流定义与运行创建逻辑。"""

    def __init__(self, workflow_repository: WorkflowRepository) -> None:
        """初始化工作流服务。

        Args:
            workflow_repository: 工作流仓储。
        """
        self._workflow_repository = workflow_repository

    def submit_definition(
        self,
        payload: WorkflowDefinitionCreate,
        template_id: str = "",
        template_version: str = "",
    ) -> tuple[WorkflowDefinitionRecord, WorkflowRunRecord]:
        """提交工作流定义并创建初始运行记录。

        Args:
            payload: 待提交的工作流定义。
            template_id: 所属模板 ID；即编即跑时为空。
            template_version: 所属模板版本。

        Returns:
            创建后的工作流定义与运行记录。
        """
        definition = self._workflow_repository.create_definition(payload)
        run = self._workflow_repository.create_run(
            definition,
            template_id=template_id,
            template_version=template_version,
        )
        self._workflow_repository.mark_run_queued(run.run_id)
        run.status = WorkflowRunStatus.QUEUED
        return definition, run

    def create_run_from_template(
        self,
        template: dict,
        runtime_inputs: dict[str, str] | None,
        created_by: str = "web",
    ) -> tuple[WorkflowDefinitionRecord, WorkflowRunRecord]:
        """基于工作流模板创建一次运行。

        Args:
            template: 模板记录，workflow 字段里是步骤序列。
            runtime_inputs: 运行时输入，键是 <步骤ID>.<参数路径>。
            created_by: 发起人。

        Returns:
            新建的运行记录定义快照与运行记录。

        Raises:
            ValueError: 运行时输入缺失。
        """
        workflow = template.get("workflow") or {}
        steps = resolve_runtime_inputs(workflow.get("steps") or [], runtime_inputs)
        payload = WorkflowDefinitionCreate(
            name=str(template.get("name") or template.get("template_id") or "工作流"),
            description=str(template.get("description") or ""),
            created_by=created_by,
            source="template",
            steps=[WorkflowStepDefinition.model_validate(step) for step in steps],
        )
        return self.submit_definition(
            payload,
            template_id=str(template.get("template_id") or ""),
            template_version=str(template.get("template_version") or ""),
        )
```

- [ ] **Step 4: 新建画布接口**

创建 `backend/app/api/routes/workflow_canvas.py`：

```python
"""API 设备画布编排接口。"""

from fastapi import APIRouter, Depends

from app.api.routes.workflows import _get_permission_service
from app.core.auth import get_current_user_required
from app.runtime import get_workflow_canvas_service
from app.schemas.workflow_canvas import (
    DeviceCanvasSaveRequest,
    DeviceCanvasValidateRequest,
    DeviceCanvasValidationResponse,
    WorkflowTemplateDetailResponse,
)
from app.services.device_permission_service import DevicePermissionService

router = APIRouter(prefix="/api/workflow-canvas", tags=["workflow-canvas"])


@router.post("/validate", response_model=DeviceCanvasValidationResponse)
def validate_canvas(
    payload: DeviceCanvasValidateRequest,
    user: dict = Depends(get_current_user_required),
) -> DeviceCanvasValidationResponse:
    """校验画布，不落库。"""
    return get_workflow_canvas_service().validate(payload.device_key, payload.graph)


@router.post("/save", response_model=WorkflowTemplateDetailResponse)
def save_canvas(
    payload: DeviceCanvasSaveRequest,
    user: dict = Depends(get_current_user_required),
    permission_service: DevicePermissionService = Depends(_get_permission_service),
) -> WorkflowTemplateDetailResponse:
    """校验并保存为新的模板版本，需要该设备的控制权限。"""
    permission_service.assert_control(user, [payload.device_key])
    author = str(user.get("username") or "web")
    record = get_workflow_canvas_service().save(payload, author)
    return WorkflowTemplateDetailResponse.model_validate(record)
```

- [ ] **Step 5: 新建统一模板接口**

创建 `backend/app/api/routes/workflow_templates.py`：

```python
"""统一的工作流模板接口：API 模板与 SmartAccess 模板放在一起。"""

from fastapi import APIRouter, Depends, HTTPException

from app.api.routes.workflows import _get_permission_service
from app.core.auth import get_current_user_required
from app.core.datetime_utils import format_datetime
from app.runtime import get_smartaccess_service, get_workflow_canvas_service
from app.schemas.workflow_canvas import (
    WorkflowTemplateDetailResponse,
    WorkflowTemplateListResponse,
)
from app.services.device_permission_service import DevicePermissionService

router = APIRouter(prefix="/api/workflow-templates", tags=["workflow-templates"])


@router.get("", response_model=WorkflowTemplateListResponse)
def list_workflow_templates(
    keyword: str | None = None,
    access_type: str | None = None,
    source: str | None = None,
    user: dict = Depends(get_current_user_required),
) -> WorkflowTemplateListResponse:
    """返回统一的工作流模板列表，按发布时间倒序。"""
    presented: list[dict] = []
    if access_type in (None, "", "api"):
        for item in get_workflow_canvas_service().list_templates(keyword=keyword):
            presented.append(_present_api_template(item))
    if access_type in (None, "", "smartaccess"):
        for item in get_smartaccess_service().list_templates(
            keyword=keyword,
            source=source,
        ):
            presented.append(_present_smartaccess_template(item))
    if source and access_type in (None, "", "api"):
        presented = [item for item in presented if item["source"] == source]
    presented.sort(key=lambda item: item["_sort_time"], reverse=True)
    for item in presented:
        item.pop("_sort_time", None)
    return WorkflowTemplateListResponse(items=presented)


@router.get(
    "/{template_id}/versions/{template_version}",
    response_model=WorkflowTemplateDetailResponse,
)
def get_workflow_template(
    template_id: str,
    template_version: str,
    user: dict = Depends(get_current_user_required),
) -> WorkflowTemplateDetailResponse:
    """读取 API 模板详情，含画布与工作流。"""
    record = get_workflow_canvas_service().get_template(template_id, template_version)
    if record is None:
        raise HTTPException(status_code=404, detail="工作流模板不存在")
    return WorkflowTemplateDetailResponse.model_validate(record)


@router.delete("/{template_id}/versions/{template_version}")
def delete_workflow_template(
    template_id: str,
    template_version: str,
    user: dict = Depends(get_current_user_required),
    permission_service: DevicePermissionService = Depends(_get_permission_service),
) -> dict:
    """删除 API 模板版本，需要该设备的控制权限。"""
    canvas_service = get_workflow_canvas_service()
    record = canvas_service.get_template(template_id, template_version)
    if record is None:
        raise HTTPException(status_code=404, detail="工作流模板不存在")
    permission_service.assert_control(user, [record.get("device_key")])
    canvas_service.delete_template(template_id, template_version)
    return {"detail": "模板已删除"}


def _present_api_template(record: dict) -> dict:
    """把 API 模板记录整理成统一列表项。

    Args:
        record: 模板记录。

    Returns:
        带 access_type 与排序键的列表项。
    """
    return {
        "access_type": "api",
        "source": record.get("source") or "web",
        "template_id": record.get("template_id", ""),
        "template_version": record.get("template_version", ""),
        "name": record.get("name", ""),
        "device_key": record.get("device_key", ""),
        "step_count": int(record.get("step_count") or 0),
        "status": record.get("status", "published"),
        "stale": bool(record.get("stale")),
        "remark": record.get("remark", ""),
        "published_by": record.get("published_by", ""),
        "published_at": format_datetime(record.get("published_at")),
        "_sort_time": str(record.get("published_at") or ""),
    }


def _present_smartaccess_template(item: dict) -> dict:
    """把 SmartAccess 模板整理成统一列表项。

    Args:
        item: SmartAccess 模板列表项。

    Returns:
        带 access_type 与排序键的列表项。
    """
    return {
        "access_type": "smartaccess",
        "source": item.get("source") or "smartaccess",
        "template_id": item.get("template_id", ""),
        "template_version": item.get("template_version", ""),
        "name": item.get("name", ""),
        "device_key": item.get("anchor_profile") or "",
        "source_device_id": item.get("source_device_id") or "",
        "step_count": int(item.get("step_count") or 0),
        "status": item.get("status", "published"),
        "stale": bool(item.get("stale")),
        "remark": item.get("remark", ""),
        "published_by": item.get("published_by", ""),
        "published_at": item.get("published_at") or "",
        "_sort_time": str(item.get("updated_at") or ""),
    }
```

- [ ] **Step 6: 给工作流接口加创建运行，并给列表补模板字段**

打开 `backend/app/api/routes/workflows.py`，做三处修改。

第一处，import 区。把

```python
from app.runtime import (
    get_device_permission_service,
    get_smartaccess_service,
    get_workflow_repository,
)
```

改成：

```python
from app.runtime import (
    get_device_permission_service,
    get_smartaccess_service,
    get_workflow_canvas_service,
    get_workflow_repository,
)
```

把 schema 的导入

```python
from app.schemas.workflow import (
    WorkflowCreateRequest,
    WorkflowCreateResponse,
    WorkflowListResponse,
    WorkflowRunDetailResponse,
    WorkflowRunListResponse,
)
```

改成：

```python
from app.schemas.workflow import (
    WorkflowCreateRequest,
    WorkflowCreateResponse,
    WorkflowListResponse,
    WorkflowRunDetailResponse,
    WorkflowRunListResponse,
)
from app.schemas.workflow_canvas import (
    WorkflowRunCreateRequest,
    WorkflowRunCreateResponse,
)
```

第二处，在 `@workflow_runs_router.get("", response_model=WorkflowRunListResponse)` 之前加：

```python
@workflow_runs_router.post("", response_model=WorkflowRunCreateResponse)
def create_workflow_run(
    payload: WorkflowRunCreateRequest,
    user: dict = Depends(get_current_user_required),
    permission_service: DevicePermissionService = Depends(_get_permission_service),
) -> WorkflowRunCreateResponse:
    """基于工作流模板创建一次运行。"""
    canvas_service = get_workflow_canvas_service()
    template = canvas_service.get_template(payload.template_id, payload.template_version)
    if template is None:
        raise HTTPException(status_code=404, detail="工作流模板不存在")
    permission_service.assert_control(user, [template.get("device_key")])
    canvas_service.assert_dispatchable(template)
    try:
        _definition, run = _get_workflow_service().create_run_from_template(
            template,
            payload.runtime_inputs,
            created_by=str(user.get("username") or "web"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return WorkflowRunCreateResponse(run_id=run.run_id, status=run.status)
```

第三处，`list_workflow_runs` 里 `speclabos_items.append` 的字典，在 `"source": "speclabos",` 的上一行加：

```python
                    "template_id": item.get("template_id") or "",
                    "template_version": item.get("template_version") or "",
```

- [ ] **Step 7: 给运行列表项补字段**

打开 `backend/app/schemas/workflow.py`，把 `WorkflowRunItem` 改成：

```python
class WorkflowRunItem(BaseModel):
    """工作流运行列表项。"""

    run_id: str
    workflow_name: str
    device_key: str = ""
    smartaccess_node_id: str = ""
    target_device_id: str = ""
    status: str = "pending"
    current_step_index: int = 0
    total_steps: int = 0
    started_at: str = "--"
    source: str = "speclabos"
    template_id: str = ""
    template_version: str = ""
```

- [ ] **Step 8: 让 SmartAccess 运行列表也带模板字段**

打开 `backend/app/services/smartaccess_service.py`，在 `list_runs` 返回的字典里，把

```python
                "source": "smartaccess",
                "template_source": item.get("template_source") or "smartaccess",
            }
```

改成：

```python
                "source": "smartaccess",
                "template_source": item.get("template_source") or "smartaccess",
                "template_id": item.get("template_id") or "",
                "template_version": item.get("template_version") or "",
            }
```

- [ ] **Step 9: 装配新服务**

打开 `backend/app/runtime.py`。在 import 区把

```python
from app.repositories.workflow_repository import WorkflowRepository
```

改成：

```python
from app.repositories.workflow_repository import WorkflowRepository
from app.repositories.workflow_template_repository import WorkflowTemplateRepository
```

在 `from app.services.smartaccess_service import SmartAccessService` 的下一行加：

```python
from app.services.workflow_canvas_service import WorkflowCanvasService
```

在 `get_workflow_repository` 函数之后加：

```python
@lru_cache(maxsize=1)
def get_workflow_template_repository() -> WorkflowTemplateRepository:
    """构建并缓存工作流模板仓储。"""
    return WorkflowTemplateRepository(get_database())


@lru_cache(maxsize=1)
def get_workflow_canvas_service() -> WorkflowCanvasService:
    """构建并缓存 API 设备画布服务。"""
    return WorkflowCanvasService(get_workflow_template_repository())
```

- [ ] **Step 10: 挂载路由**

打开 `backend/app/api/app_factory.py`。在 import 区把

```python
from app.api.routes import (
    auth,
    data_assets,
    devices,
    external_experiment_dispatches,
    health,
    logs,
    smartaccess,
    smartaccess_canvas,
    tools,
    workflows,
)
```

改成：

```python
from app.api.routes import (
    auth,
    data_assets,
    devices,
    external_experiment_dispatches,
    health,
    logs,
    smartaccess,
    smartaccess_canvas,
    tools,
    workflow_canvas,
    workflow_templates,
    workflows,
)
```

在 `application.include_router(workflows.router)` 的上一行加：

```python
    application.include_router(workflow_canvas.router)
    application.include_router(workflow_templates.router)
```

- [ ] **Step 11: 运行测试，确认通过**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_workflow_template_routes.py tests/test_workflow_routes.py tests/test_workflow_service.py tests/test_smartaccess_routes.py -q`
Expected: 全部通过，新增 10 个。

- [ ] **Step 12: 提交**

```bash
cd E:/github_project/SpecLabOS && git add backend/app/api/routes/workflow_canvas.py backend/app/api/routes/workflow_templates.py backend/app/api/routes/workflows.py backend/app/api/app_factory.py backend/app/schemas/workflow.py backend/app/services/workflow_service.py backend/app/services/smartaccess_service.py backend/app/runtime.py backend/tests/test_workflow_template_routes.py
git commit -m "新增画布校验保存、统一模板列表与基于模板下发" -m "- POST /api/workflow-canvas/validate 与 /save
- GET /api/workflow-templates 把 API 模板与 SmartAccess 模板拼在一起，可按接入方式与来源筛选
- POST /api/workflow-runs 基于模板创建运行，下发前复核设备能力是否变化
- 两种来源的任务列表都带上所属模板"
```

---

### Task 12: 运行详情统一（事件与数据结果）

**Files:**
- Modify: `backend/app/repositories/event_repository.py`（`__init__`）
- Create: `backend/app/services/workflow_run_service.py`
- Modify: `backend/app/api/routes/workflows.py`（import 区、`get_workflow_run_detail`、新增数据绑定接口）
- Modify: `backend/app/schemas/workflow.py`（`WorkflowRunDetailResponse` 补 `device_key`）
- Modify: `backend/app/runtime.py`（补 `WorkflowRunService` 的导入与装配）
- Create: `backend/tests/test_workflow_run_detail.py`

**Interfaces:**
- Consumes: `EventRepository.get_events(run_id)`、`DataAssetRepository.find_files_by_run` / `find_unbound_files_in_window` / `bind_file_to_run` / `unbind_file_from_run`、`SmartAccessService.bind_data_file` / `unbind_data_file`。
- Produces:
  - `EventRepository(database=None)`，不传时取默认连接。
  - `app.services.workflow_run_service.serialize_run_event(event, step_runs) -> dict`。
  - `WorkflowRunService(workflow_repository, smartaccess_service, data_repository=None, event_repository=None)`：`.attachments(run_record) -> {"events", "data_files", "data_suggestions"}`、`.bind_data_file(run_id, file_id) -> dict`、`.unbind_data_file(run_id, file_id) -> dict`。SmartAccess 运行自动转给 SmartAccess 服务。
  - `app.runtime.get_workflow_run_service()`。
  - `GET /api/workflow-runs/{run_id}` 对 API 运行也返回 `events`、`data_files`、`data_suggestions`。
  - `POST /api/workflow-runs/{run_id}/data-bindings`（请求体 `{"file_id": "…"}`）与 `DELETE /api/workflow-runs/{run_id}/data-bindings/{file_id}`，两种运行通用。

- [ ] **Step 1: 写失败的测试**

创建 `backend/tests/test_workflow_run_detail.py`：

```python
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
    assert [event["event_type"] for event in body["events"]] == ["step_started"]
    assert [item["filename"] for item in body["data_suggestions"]] == ["suggest.csv"]
    assert body["data_files"] == []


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
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_workflow_run_detail.py -q`
Expected: FAIL，收集阶段就报 `ModuleNotFoundError: No module named 'app.services.workflow_run_service'`。

- [ ] **Step 3: 让事件仓储可以传入数据库**

打开 `backend/app/repositories/event_repository.py`，把 `__init__` 改成：

```python
    def __init__(self, database=None) -> None:
        """初始化事件仓储，确保索引存在。

        Args:
            database: MongoDB 数据库实例；不传时取默认连接。
        """
        self._collection = (database or get_database())[self.COLLECTION]
        self._collection.create_index([("run_id", 1), ("timestamp", 1)])
        self._collection.create_index([("device_id", 1), ("timestamp", -1)])
```

- [ ] **Step 4: 新建运行详情服务**

创建 `backend/app/services/workflow_run_service.py`：

```python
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
```

- [ ] **Step 5: 给运行接口加详情扩展与数据绑定**

打开 `backend/app/api/routes/workflows.py`。

先给详情的 Schema 补一个字段：打开 `backend/app/schemas/workflow.py`，在 `WorkflowRunDetailResponse` 里，把

```python
    source: str = "speclabos"
    template_id: str = ""
```

改成：

```python
    source: str = "speclabos"
    device_key: str = ""
    template_id: str = ""
```

然后改路由。import 区，把

```python
from app.runtime import (
    get_device_permission_service,
    get_smartaccess_service,
    get_workflow_canvas_service,
    get_workflow_repository,
)
```

改成：

```python
from app.runtime import (
    get_device_permission_service,
    get_smartaccess_service,
    get_workflow_canvas_service,
    get_workflow_repository,
    get_workflow_run_service,
)
```

在 `from app.services.workflow_service import WorkflowService` 的下一行加：

```python
from app.api.routes.smartaccess import require_smartaccess_auth
```

把 `get_workflow_run_detail` 里最后那个 `return WorkflowRunDetailResponse(` 所在的表达式替换成：

```python
    attachments = get_workflow_run_service().attachments(item)
    return WorkflowRunDetailResponse(
        run_id=item["run_id"],
        workflow_name=item["workflow_name"],
        status=item["status"],
        current_step_index=item.get("current_step_index", 0),
        total_steps=item.get("total_steps", 0),
        started_at=format_datetime(item.get("started_at") or item.get("created_at")),
        finished_at=format_datetime(item.get("finished_at"))
        if item.get("finished_at")
        else "",
        trigger_source=item.get("trigger_source", "manual"),
        operator_name=item.get("created_by", "system"),
        source="speclabos",
        device_key=(
            (item.get("step_runs") or [{}])[0].get("device_key", "")
            if item.get("step_runs")
            else ""
        ),
        template_id=item.get("template_id") or "",
        template_version=item.get("template_version") or "",
        steps=[
            {
                "name": step["display_name"],
                "status": step["status"],
                "started_at": format_datetime(step.get("started_at")) if step.get("started_at") else "",
                "finished_at": format_datetime(step.get("finished_at")) if step.get("finished_at") else "",
                "description": step.get("params", {}).get("description", ""),
                "params": step.get("params", {}),
                "result": step.get("result"),
            }
            for step in item.get("step_runs", [])
        ],
        events=attachments["events"],
        data_files=attachments["data_files"],
        data_suggestions=attachments["data_suggestions"],
    )
```

在 `get_workflow_run_detail` 函数之后加两个接口：

```python
@workflow_runs_router.post("/{run_id}/data-bindings")
def bind_run_data_file(
    run_id: str,
    payload: dict,
    auth_context: dict = Depends(require_smartaccess_auth),
) -> dict:
    """把数据文件绑定到运行，API 运行与 SmartAccess 运行通用。"""
    file_id = str((payload or {}).get("file_id") or "").strip()
    if not file_id:
        raise HTTPException(status_code=400, detail="缺少 file_id")
    return get_workflow_run_service().bind_data_file(run_id, file_id)


@workflow_runs_router.delete("/{run_id}/data-bindings/{file_id}")
def unbind_run_data_file(
    run_id: str,
    file_id: str,
    auth_context: dict = Depends(require_smartaccess_auth),
) -> dict:
    """解除数据文件与运行的绑定。"""
    return get_workflow_run_service().unbind_data_file(run_id, file_id)
```

- [ ] **Step 6: 装配运行详情服务**

打开 `backend/app/runtime.py`。在 `from app.services.workflow_canvas_service import WorkflowCanvasService` 的下一行加：

```python
from app.services.workflow_run_service import WorkflowRunService
```

在 `get_workflow_canvas_service` 函数之后加：

```python
@lru_cache(maxsize=1)
def get_workflow_run_service() -> WorkflowRunService:
    """构建并缓存工作流运行详情服务。"""
    return WorkflowRunService(
        workflow_repository=get_workflow_repository(),
        smartaccess_service=get_smartaccess_service(),
        data_repository=DataAssetRepository(),
        event_repository=get_event_repository(),
    )
```

- [ ] **Step 7: 运行测试，确认通过**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest tests/test_workflow_run_detail.py tests/test_workflow_template_routes.py tests/test_smartaccess_routes.py tests/test_smartaccess_service.py -q`
Expected: 全部通过，新增 6 个。

- [ ] **Step 8: 跑一遍全量测试**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest -q`
Expected: `284 passed`（268 加 Task 11 的 10 个、Task 12 的 6 个）。

- [ ] **Step 9: 提交**

```bash
cd E:/github_project/SpecLabOS && git add backend/app/repositories/event_repository.py backend/app/services/workflow_run_service.py backend/app/api/routes/workflows.py backend/app/schemas/workflow.py backend/app/runtime.py backend/tests/test_workflow_run_detail.py
git commit -m "运行详情对 API 任务也提供事件与数据结果" -m "- 运行事件整理成与 SmartAccess 一致的字段
- 建议关联按设备加任务时间窗计算，规则与 SmartAccess 运行一致
- 数据绑定接口扩展到所有任务，SmartAccess 运行仍转给原服务"
```

---
## 前端

前端没有自动化测试，每个任务只做两项检查：`npm run build` 通过、提交。样式类名沿用现有的 `sa-canvas-*` 前缀，样式文件整体搬进内核目录。

### Task 13: 抽出画布内核，SmartAccess 画布改用内核

把 SmartAccess 画布里通用的部分搬进 `canvasKit`，SmartAccess 画布改为登记自己的节点。做完这个任务，SmartAccess 画布的外观和行为保持不变，并支持用 `?device_id=` 预选设备。

**Files:**
- Move: `frontend/src/styles/smartaccess-canvas.css` → `frontend/src/components/canvasKit/canvas-kit.css`
- Create: `frontend/src/components/canvasKit/graphRules.js`
- Create: `frontend/src/components/canvasKit/canvasContext.js`
- Create: `frontend/src/components/canvasKit/icons.jsx`
- Create: `frontend/src/components/canvasKit/CanvasNode.jsx`
- Create: `frontend/src/components/canvasKit/CanvasEditor.jsx`
- Create: `frontend/src/components/canvasKit/NodePalette.jsx`
- Create: `frontend/src/components/canvasKit/CanvasShell.jsx`
- Create: `frontend/src/components/canvasKit/SaveTemplateDialog.jsx`
- Create: `frontend/src/components/canvasKit/DevicePicker.jsx`
- Create: `frontend/src/components/smartaccessCanvas/saCanvasRegistry.js`
- Modify: `frontend/src/components/smartaccessCanvas/canvasModel.js`（整个文件重写）
- Modify: `frontend/src/components/smartaccessCanvas/StepNodeForm.jsx:6`（一行 import）
- Delete: `frontend/src/components/smartaccessCanvas/CanvasEditor.jsx`、`StepNode.jsx`、`NodePalette.jsx`、`SaveTemplateDialog.jsx`、`DevicePicker.jsx`、`canvasContext.js`、`nodeIcons.jsx`
- Modify: `frontend/src/pages/SmartAccessCanvasPage.jsx`（整个文件重写）

**Interfaces:**
- Produces（内核对外）:
  - `graphRules.js`：`LAYOUT_GAP`、`LAYOUT_Y`、`NODE_MIME`、`nextNodeId()`、`buildInitialFlow()`、`chainOrder(nodes, edges, isActionType)`、`canConnect(nodes, edges, connection)`、`applyConnection(edges, connection)`、`insertNodeAtEnd(nodes, edges, node)`、`removeNode(nodes, edges, nodeId, isActionType)`、`applyDeletion(nodes, edges, deletion, isActionType)`、`autoLayout(nodes, edges, isActionType)`、`applySeq(nodes, edges, isActionType)`、`serializeGraph({ format, deviceField, deviceId, nodes, edges, isActionType })`、`graphToFlow(graph, { isActionType, prepareData })`。
  - `useCanvasActions()`：`{ updateNodeData, removeNode, issues, readOnly, getNodeMeta, getPreviousNodes, ...各画布自己的附加信息 }`。
  - `CanvasEditor` 的 props：`nodeTypes`、`nodeMeta`、`model`、`initialGraph`、`readOnly`、`contextValue`、`issues`、`onChange`、`mimeType`；命令句柄 `addNode(type, position, data)`、`autoLayout()`、`fitView(options)`、`focusNode(nodeId)`。
  - `model` 是一组图规则函数：`isActionType(type)`、`canConnect`、`applyConnection(edges, connection)`、`chainOrder(nodes, edges)`、`insertNode(nodes, edges, type, position, data)`、`removeNode(nodes, edges, nodeId)`、`applyDeletion(nodes, edges, deletion)`、`autoLayout(nodes, edges)`、`applySeq(nodes, edges)`、`serialize(nodes, edges)`、`buildInitialFlow()`、`graphToFlow(graph)`。
  - 节点登记项的字段：`kind`（`terminal` 或 `action`）、`label`、`color`、`icon`、`summarize(data, type) -> { title, detail }`、`FormComponent`（收到 `type`、`data`、`disabled`、`onChange(patch)`、`previousNodes`）、`showId`（为 true 且节点没有执行序号时，右上角显示节点 ID）。
  - `CanvasShell` 的 props：`onBack`、`crumb`、`badge`、`title`、`meta`、`toolbar`、`alert`、`palette`、`validation`（`{ status, text, onClick }`，不需要时传 null）、`children`。
  - `NodePalette` 的 props：`groups`（每项 `{ key, label, color, items }`，item 为 `{ key, type, data, label, description, icon }`）、`onAdd(item)`、`onDragStart(event, item)`、`hint`。
  - `DevicePicker` 的 props：`open`、`onCancel`、`onConfirm(candidate)`、`kinds`（`["smartaccess", "api"]` 的子集）、`description`。`candidate` 形如 `{ kind, key, device_id, name, image_url, node_id, anchors_revision }`。
  - `icons.jsx`：`NodeIcon` 与 `registerIcons({ name: Component })`。

- [ ] **Step 1: 搬样式文件**

```bash
cd E:/github_project/SpecLabOS && mkdir -p frontend/src/components/canvasKit && git mv frontend/src/styles/smartaccess-canvas.css frontend/src/components/canvasKit/canvas-kit.css
```

- [ ] **Step 2: 新建单链规则**

创建 `frontend/src/components/canvasKit/graphRules.js`：

```js
/** 自动布局时相邻节点的水平间距（像素）。 */
export const LAYOUT_GAP = 340;

/** 自动布局时节点所在的纵坐标（像素）。 */
export const LAYOUT_Y = 200;

/** 从节点库拖拽时写入 dataTransfer 的类型标识。 */
export const NODE_MIME = "application/speclabos-canvas-node";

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
  return {
    nodes: [
      { id: "start", type: "start", position: { x: 0, y: LAYOUT_Y }, data: {}, deletable: false },
      { id: "end", type: "end", position: { x: LAYOUT_GAP, y: LAYOUT_Y }, data: {}, deletable: false },
    ],
    edges: [{ id: "e-start-end", source: "start", target: "end" }],
  };
}

/**
 * 计算从开始到结束的单链上的动作节点顺序。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *     isActionType: 判断节点类型是否为动作节点。
 *
 * Returns:
 *     order 为按执行顺序排列的动作节点；不满足单链时 order 为空数组，error 含 nodeId 与 message。
 */
export function chainOrder(nodes, edges, isActionType) {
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
 * 把一个现成的节点接到链路末尾（结束节点之前）。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *     node: 新节点，含 id、type、position、data。
 *
 * Returns:
 *     含 nodes 与 edges 的新对象；结束节点必要时右移，始终排在新节点右侧。
 */
export function insertNodeAtEnd(nodes, edges, node) {
  const intoEnd = edges.find((edge) => edge.target === "end");
  const rest = edges.filter((edge) => !intoEnd || edge.id !== intoEnd.id);
  const lastId = intoEnd ? intoEnd.source : "start";
  // 结束节点始终排在新节点右侧，避免两者重叠。
  const endX = Math.max(
    nodes.find((item) => item.type === "end")?.position?.x ?? 0,
    node.position.x + LAYOUT_GAP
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
 *     isActionType: 判断节点类型是否为动作节点。
 *
 * Returns:
 *     含 nodes 与 edges 的新对象；起止节点不会被删除。
 */
export function removeNode(nodes, edges, nodeId, isActionType) {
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
 *     isActionType: 判断节点类型是否为动作节点。
 *
 * Returns:
 *     含 nodes 与 edges 的新对象。
 */
export function applyDeletion(nodes, edges, deletion, isActionType) {
  const deletedIds = new Set((deletion?.nodes || []).map((node) => node.id));
  let nextNodes = nodes;
  let nextEdges = edges.filter(
    (edge) =>
      !(deletion?.edges || []).some((deleted) => deleted.id === edge.id) ||
      deletedIds.has(edge.source) ||
      deletedIds.has(edge.target)
  );
  (deletion?.nodes || []).forEach((node) => {
    const next = removeNode(nextNodes, nextEdges, node.id, isActionType);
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
 *     isActionType: 判断节点类型是否为动作节点。
 *
 * Returns:
 *     重新排布后的节点列表。
 */
export function autoLayout(nodes, edges, isActionType) {
  const { order } = chainOrder(nodes, edges, isActionType);
  const xOf = new Map([["start", 0]]);
  order.forEach((node, index) => xOf.set(node.id, (index + 1) * LAYOUT_GAP));
  xOf.set("end", (order.length + 1) * LAYOUT_GAP);
  return nodes.map((node) =>
    xOf.has(node.id) ? { ...node, position: { x: xOf.get(node.id), y: LAYOUT_Y } } : node
  );
}

/**
 * 给链上的动作节点写入执行序号（data.seq），不在链上的清空。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *     isActionType: 判断节点类型是否为动作节点。
 *
 * Returns:
 *     新的节点列表；没有任何变化时返回原数组。
 */
export function applySeq(nodes, edges, isActionType) {
  const { order, error } = chainOrder(nodes, edges, isActionType);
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
 *     format: 画布格式标识，如 sa-canvas/v1。
 *     deviceField: 设备标识在画布 JSON 里的字段名。
 *     deviceId: 设备标识。
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *     isActionType: 判断节点类型是否为动作节点。
 *
 * Returns:
 *     符合格式约定的画布 JSON。
 */
export function serializeGraph({ format, deviceField, deviceId, nodes, edges, isActionType }) {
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
    format,
    [deviceField]: deviceId,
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
 * 把保存的画布 JSON 还原成运行时状态。
 *
 * Args:
 *     graph: 画布 JSON。
 *     options.isActionType: 判断节点类型是否为动作节点。
 *     options.prepareData: 整理节点 data 的函数，入参是节点类型与保存的 data。
 *
 * Returns:
 *     含 nodes 与 edges 的对象。
 */
export function graphToFlow(graph, { isActionType, prepareData } = {}) {
  const nodes = (graph?.nodes || []).map((node) => {
    const action = isActionType ? isActionType(node.type) : true;
    const data = node.data || {};
    return {
      id: node.id,
      type: node.type,
      position: { x: node.position?.x || 0, y: node.position?.y || 0 },
      data: action && prepareData ? prepareData(node.type, data) : action ? { ...data } : {},
      deletable: action ? undefined : false,
    };
  });
  const edges = (graph?.edges || []).map((edge, index) => ({
    id: edge.id || `e${index}`,
    source: edge.source,
    target: edge.target,
  }));
  return { nodes, edges };
}
```

- [ ] **Step 3: 新建上下文与图标**

创建 `frontend/src/components/canvasKit/canvasContext.js`：

```js
import { createContext, useContext } from "react";

/** 画布内节点可用的操作与只读信息。 */
export const CanvasActionsContext = createContext(null);

/**
 * 读取画布操作上下文。
 *
 * Returns:
 *     { updateNodeData, removeNode, issues, readOnly, getNodeMeta, getPreviousNodes, 各画布自己的附加信息 }；
 *     在画布外使用时为 null。
 */
export function useCanvasActions() {
  return useContext(CanvasActionsContext);
}
```

创建 `frontend/src/components/canvasKit/icons.jsx`：

```jsx
import React from "react";
import {
  AimOutlined,
  CheckCircleOutlined,
  ControlOutlined,
  EditOutlined,
  EnterOutlined,
  ExperimentOutlined,
  HourglassOutlined,
  KeyOutlined,
  PlayCircleOutlined,
  ScanOutlined,
  SearchOutlined,
  SelectOutlined,
  ThunderboltOutlined,
} from "@ant-design/icons";

const ICONS = {
  start: PlayCircleOutlined,
  end: CheckCircleOutlined,
  click: AimOutlined,
  double_click: SelectOutlined,
  type: EditOutlined,
  hotkey: KeyOutlined,
  press_enter: EnterOutlined,
  ocr: ScanOutlined,
  wait: HourglassOutlined,
  capability: ThunderboltOutlined,
  task: ExperimentOutlined,
  control: ControlOutlined,
  query: SearchOutlined,
};

/**
 * 登记额外的图标，供各画布扩展。
 *
 * Args:
 *     icons: 图标映射，键是图标名，值是 antd 图标组件。
 */
export function registerIcons(icons) {
  Object.assign(ICONS, icons);
}

/**
 * 节点图标：按图标名取图标。
 *
 * Args:
 *     props.name: 节点登记项里的 icon 名。
 *     props.size: 图标尺寸（像素），默认 14。
 *
 * Returns:
 *     图标元素；未知名称返回 null。
 */
export default function NodeIcon({ name, size = 14 }) {
  const Icon = ICONS[name];
  return Icon ? <Icon style={{ fontSize: size }} /> : null;
}
```

- [ ] **Step 4: 新建通用节点卡片**

创建 `frontend/src/components/canvasKit/CanvasNode.jsx`：

```jsx
import React from "react";
import { Handle, Position } from "@xyflow/react";
import { CloseOutlined } from "@ant-design/icons";
import NodeIcon from "./icons";
import { useCanvasActions } from "./canvasContext";

const DEFAULT_META = { label: "", kind: "action", color: "#0d4f8c" };

/**
 * 通用节点卡片：起止节点显示为胶囊；动作节点未展开时显示标题与参数摘要，展开后显示登记的参数表单。
 * 卡片的强调色（头部浅色底、连接点描边、选中描边）取自节点登记项的 color。
 *
 * React Flow 会传入 id、type、data、selected。
 *
 * Returns:
 *     节点卡片元素。
 */
export default function CanvasNode({ id, type, data, selected }) {
  const actions = useCanvasActions() || {};
  const meta = (actions.getNodeMeta && actions.getNodeMeta(type)) || {
    ...DEFAULT_META,
    label: type,
  };
  const readOnly = Boolean(actions.readOnly);
  const color = meta.color || DEFAULT_META.color;

  if (meta.kind === "terminal") {
    return (
      <div
        className={`sa-canvas-terminal${selected ? " is-selected" : ""}`}
        style={{ "--node-color": color }}
      >
        {type === "end" && (
          <Handle type="target" position={Position.Left} className="sa-canvas-handle" />
        )}
        <NodeIcon name={meta.icon} size={12} />
        <span>{meta.label}</span>
        {type === "start" && (
          <Handle type="source" position={Position.Right} className="sa-canvas-handle" />
        )}
      </div>
    );
  }

  const nodeIssues = (actions.issues || []).filter((issue) => issue.node_id === id);
  const { title, detail } = meta.summarize
    ? meta.summarize(data, type)
    : { title: meta.label, detail: "" };
  const className = [
    "sa-canvas-node",
    selected ? "is-selected" : "",
    nodeIssues.length ? "has-error" : "",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <div className={className} style={{ "--node-color": color }}>
      <Handle type="target" position={Position.Left} className="sa-canvas-handle" />
      <div className="sa-canvas-node__header">
        <span className="sa-canvas-node__icon">
          <NodeIcon name={meta.icon} size={14} />
        </span>
        <span className="sa-canvas-node__texts">
          <span className="sa-canvas-node__title" title={title}>
            {title}
          </span>
          <span className="sa-canvas-node__summary" title={detail}>
            {detail}
          </span>
        </span>
        {data.seq || meta.showId ? (
          <span
            className="sa-canvas-node__seq"
            title={meta.showId && !data.seq ? `步骤 ID：${id}` : ""}
          >
            {data.seq || id}
          </span>
        ) : null}
        {!readOnly && (
          <button
            type="button"
            className="nodrag sa-canvas-node__close"
            aria-label="删除节点"
            title="删除节点"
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
      {selected && meta.FormComponent ? (
        <div
          className="nodrag nowheel sa-canvas-node__form"
          onClick={(event) => event.stopPropagation()}
        >
          <meta.FormComponent
            type={type}
            data={data}
            disabled={readOnly}
            previousNodes={actions.getPreviousNodes ? actions.getPreviousNodes(id) : []}
            onChange={(patch) => actions.updateNodeData(id, patch)}
          />
        </div>
      ) : null}
      <Handle type="source" position={Position.Right} className="sa-canvas-handle" />
    </div>
  );
}
```

- [ ] **Step 5: 新建通用编辑器**

创建 `frontend/src/components/canvasKit/CanvasEditor.jsx`：

```jsx
import React, {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useMemo,
  useRef,
  useState,
} from "react";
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
import CanvasNode from "./CanvasNode";
import { CanvasActionsContext } from "./canvasContext";
import { LAYOUT_GAP, LAYOUT_Y, NODE_MIME } from "./graphRules";

/** 连线：平滑曲线加流动虚线和箭头。 */
const DEFAULT_EDGE_OPTIONS = {
  animated: true,
  markerEnd: { type: MarkerType.ArrowClosed, color: "#a9b4c4", width: 18, height: 18 },
};

/**
 * 解析拖入画布的节点库数据：JSON 里带 type 与 data，否则整段文本就是节点类型。
 *
 * Args:
 *     raw: dataTransfer 里的文本。
 *
 * Returns:
 *     含 type 与 data 的对象。
 */
function parseDragPayload(raw) {
  if (raw && raw.startsWith("{")) {
    try {
      const parsed = JSON.parse(raw);
      return { type: parsed.type, data: parsed.data };
    } catch (error) {
      return { type: "", data: undefined };
    }
  }
  return { type: raw, data: undefined };
}

const CanvasEditorInner = forwardRef(function CanvasEditorInner(
  {
    nodeTypes,
    nodeMeta,
    model,
    initialGraph,
    readOnly,
    contextValue,
    issues,
    onChange,
    mimeType = NODE_MIME,
  },
  ref
) {
  const initial = useMemo(
    () => (initialGraph ? model.graphToFlow(initialGraph) : model.buildInitialFlow()),
    [initialGraph, model]
  );
  const [nodes, setNodes, onNodesChange] = useNodesState(initial.nodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState(initial.edges);
  const { screenToFlowPosition, fitView } = useReactFlow();
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;

  useEffect(() => {
    setNodes((current) => model.applySeq(current, edges));
    onChangeRef.current?.(model.serialize(nodes, edges));
  }, [nodes, edges, model, setNodes]);

  /**
   * 同一时刻只展开一个节点（展开即选中）。React Flow 在按下和开始拖动时也会自己改选中态，
   * 这里始终以展开态为准，所以拖动不会展开节点，只有点击卡片才会切换。
   */
  const [expandedId, setExpandedId] = useState(null);
  useEffect(() => {
    setNodes((current) => {
      let changed = false;
      const next = current.map((node) => {
        const want = node.id === expandedId;
        if (Boolean(node.selected) !== want) {
          changed = true;
          return { ...node, selected: want };
        }
        return node;
      });
      return changed ? next : current;
    });
  }, [nodes, expandedId, setNodes]);

  /** 点击节点卡片：未展开则展开，已展开则收起。 */
  const onNodeClick = useCallback((_event, node) => {
    setExpandedId((current) => (current === node.id ? null : node.id));
  }, []);

  /** 点击画布空白：收起当前展开的节点。 */
  const onPaneClick = useCallback(() => setExpandedId(null), []);

  /**
   * 在指定位置添加节点；未指定位置时新节点落在结束节点原来的位置。
   *
   * Args:
   *     type: 节点类型。
   *     position: 坐标，可为空。
   *     data: 节点库预置的节点数据，可为空。
   */
  const addNode = useCallback(
    (type, position, data) => {
      if (!model.isActionType(type)) {
        return;
      }
      const endNode = nodes.find((node) => node.type === "end");
      const spot = position || {
        x: endNode?.position?.x ?? LAYOUT_GAP,
        y: endNode?.position?.y ?? LAYOUT_Y,
      };
      const next = model.insertNode(nodes, edges, type, spot, data);
      setNodes(next.nodes);
      setEdges(next.edges);
    },
    [nodes, edges, model, setNodes, setEdges]
  );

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

  const removeNodeById = useCallback(
    (nodeId) => {
      const next = model.removeNode(nodes, edges, nodeId);
      setNodes(next.nodes);
      setEdges(next.edges);
    },
    [nodes, edges, model, setNodes, setEdges]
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
      const verdict = model.canConnect(nodes, edges, connection);
      if (!verdict.ok) {
        message.info(verdict.reason);
        return;
      }
      setEdges((current) => model.applyConnection(current, connection));
    },
    [nodes, edges, model, setEdges]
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
      const next = model.applyDeletion(nodes, edges, deletion);
      setNodes(next.nodes);
      setEdges(next.edges);
      return false;
    },
    [nodes, edges, model, setNodes, setEdges]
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
      const payload = parseDragPayload(event.dataTransfer.getData(mimeType));
      if (readOnly || !model.isActionType(payload.type)) {
        return;
      }
      addNode(
        payload.type,
        screenToFlowPosition({ x: event.clientX, y: event.clientY }),
        payload.data
      );
    },
    [addNode, mimeType, model, readOnly, screenToFlowPosition]
  );

  /** 链上排在指定节点之前的动作节点，供表单里的参数引用使用。 */
  const getPreviousNodes = useCallback(
    (nodeId) => {
      const { order } = model.chainOrder(nodes, edges);
      const index = order.findIndex((node) => node.id === nodeId);
      return index > 0 ? order.slice(0, index) : [];
    },
    [nodes, edges, model]
  );

  useImperativeHandle(
    ref,
    () => ({
      addNode,
      autoLayout: () => setNodes((current) => model.autoLayout(current, edges)),
      fitView: (options) => fitView(options),
      focusNode: (nodeId) => {
        setExpandedId(nodeId);
        fitView({ nodes: [{ id: nodeId }], duration: 400, maxZoom: 1 });
      },
    }),
    [addNode, edges, fitView, model, setNodes]
  );

  const actions = useMemo(
    () => ({
      updateNodeData,
      removeNode: removeNodeById,
      issues: issues || [],
      readOnly: Boolean(readOnly),
      getPreviousNodes,
      ...(contextValue || {}),
    }),
    [updateNodeData, removeNodeById, issues, readOnly, getPreviousNodes, contextValue]
  );

  return (
    <CanvasActionsContext.Provider value={actions}>
      <div className="sa-canvas-flow">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          onNodesChange={onNodesChange}
          onEdgesChange={onEdgesChange}
          nodeTypes={nodeTypes}
          defaultEdgeOptions={DEFAULT_EDGE_OPTIONS}
          onConnect={onConnect}
          onNodeClick={onNodeClick}
          onPaneClick={onPaneClick}
          connectionRadius={30}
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
          <Background variant="dots" gap={22} size={1.6} color="#c4ccd8" />
          <Controls showInteractive={false} />
          <MiniMap
            nodeColor={(node) => nodeMeta?.[node.type]?.color || "#94a3b8"}
            nodeStrokeRadius={3}
            maskColor="rgb(244, 246, 248, 0.72)"
          />
        </ReactFlow>
      </div>
    </CanvasActionsContext.Provider>
  );
});

/**
 * 通用画布编辑器：图规则、节点登记项与节点间共享的信息由外部传入。
 *
 * Args:
 *     props.nodeTypes: 节点类型到渲染组件的映射。
 *     props.nodeMeta: 节点登记项，键是节点类型。
 *     props.model: 图规则函数集合。
 *     props.initialGraph: 打开时还原的画布 JSON；为空时新建一张空画布。
 *     props.readOnly: 只读时为 true。
 *     props.contextValue: 节点表单可以读到的附加信息。
 *     props.issues: 校验问题列表。
 *     props.onChange: 画布内容变化回调，参数是序列化后的画布 JSON。
 *     props.mimeType: 拖拽时写入 dataTransfer 的类型标识。
 *     ref: 命令句柄，提供 addNode、autoLayout、fitView、focusNode。
 *
 * Returns:
 *     画布编辑器元素。
 */
const CanvasEditor = forwardRef(function CanvasEditor(props, ref) {
  return (
    <ReactFlowProvider>
      <CanvasEditorInner {...props} ref={ref} />
    </ReactFlowProvider>
  );
});

export default CanvasEditor;
```

- [ ] **Step 6: 新建节点库面板与页面外壳**

创建 `frontend/src/components/canvasKit/NodePalette.jsx`：

```jsx
import React from "react";
import NodeIcon from "./icons";

/**
 * 画布左侧的节点库，按分组渲染；点击或拖入画布添加。
 *
 * Args:
 *     props.groups: 分组列表，每项含 key、label、color、items；item 含 key、type、data、label、description、icon。
 *     props.onAdd: 点击添加的回调，参数是被点的节点库条目。
 *     props.onDragStart: 开始拖拽的回调，参数是事件与节点库条目。
 *     props.hint: 面板底部的操作提示。
 *
 * Returns:
 *     节点库面板。
 */
export default function NodePalette({ groups, onAdd, onDragStart, hint }) {
  const visible = (groups || []).filter((group) => group.items.length);
  return (
    <aside className="sa-canvas-palette">
      <div className="sa-canvas-palette__scroll">
        {visible.map((group) => (
          <div
            key={group.key}
            className="sa-canvas-palette__group"
            style={{ "--group-color": group.color }}
          >
            <div className="sa-canvas-palette__group-title">
              <span className="sa-canvas-palette__mark" />
              {group.label}
              <small>{group.items.length}</small>
            </div>
            {group.items.map((item) => (
              <div
                key={item.key || item.type}
                className="sa-canvas-palette__item"
                draggable
                title={`${item.label}：${item.description || ""}`}
                onDragStart={(event) => onDragStart(event, item)}
                onClick={() => onAdd(item)}
              >
                <span className="sa-canvas-palette__icon">
                  <NodeIcon name={item.icon} size={15} />
                </span>
                <span className="sa-canvas-palette__texts">
                  <span className="sa-canvas-palette__name">{item.label}</span>
                  <span className="sa-canvas-palette__desc">{item.description}</span>
                </span>
              </div>
            ))}
          </div>
        ))}
      </div>
      {hint ? <div className="sa-canvas-palette__hint">{hint}</div> : null}
    </aside>
  );
}
```

创建 `frontend/src/components/canvasKit/CanvasShell.jsx`：

```jsx
import React from "react";
import { Button, Space } from "antd";
import { ArrowLeftOutlined, CheckCircleFilled, ExclamationCircleOutlined } from "@ant-design/icons";

/**
 * 画布页外壳：标题条、工具栏、主体（节点库加画布）与底部校验条。
 *
 * Args:
 *     props.onBack: 点「返回」的回调。
 *     props.crumb: 标题条里的面包屑文字。
 *     props.badge: 标题条右侧的徽标，通常是模板 ID 加版本。
 *     props.title: 工具栏里的标题。
 *     props.meta: 标题旁的说明，如设备名。
 *     props.toolbar: 工具栏右侧的按钮组。
 *     props.alert: 标题下方的整行提示，不需要时传 null。
 *     props.palette: 左侧节点库，不需要时传 null。
 *     props.validation: 底部校验条 { status, text, onClick }，status 取 ok、issues、pending；不需要时传 null。
 *     props.children: 中间的画布。
 *
 * Returns:
 *     画布页外壳元素。
 */
export default function CanvasShell({
  onBack,
  crumb,
  badge,
  title,
  meta,
  toolbar,
  alert,
  palette,
  validation,
  children,
}) {
  return (
    <div className="sa-canvas-page">
      <header className="sa-canvas-header">
        <div className="sa-canvas-header__strip">
          <Button
            className="sa-canvas-header__back"
            type="text"
            size="small"
            icon={<ArrowLeftOutlined />}
            onClick={onBack}
          >
            返回
          </Button>
          <span className="sa-canvas-header__crumb">{crumb}</span>
          <div className="sa-canvas-header__spacer" />
          {badge}
        </div>
        <div className="sa-canvas-toolbar">
          <div className="sa-canvas-toolbar__heading">
            <span className="sa-canvas-toolbar__title" title={title}>
              {title}
            </span>
            {meta ? <span className="sa-canvas-toolbar__meta">{meta}</span> : null}
          </div>
          <div className="sa-canvas-header__spacer" />
          <Space size={8}>{toolbar}</Space>
        </div>
      </header>
      {alert}
      <div className="sa-canvas-body">
        {palette}
        <main className="sa-canvas-canvas">{children}</main>
      </div>
      {validation ? (
        <div
          className={`sa-canvas-validation${validation.status === "issues" ? " has-issues" : ""}`}
          role="status"
          style={{ cursor: validation.status === "issues" ? "pointer" : "default" }}
          onClick={validation.onClick}
        >
          {validation.status === "issues" ? (
            <ExclamationCircleOutlined />
          ) : validation.status === "ok" ? (
            <CheckCircleFilled />
          ) : null}
          {validation.text}
        </div>
      ) : null}
    </div>
  );
}
```

- [ ] **Step 7: 新建保存弹窗与选设备窗口**

创建 `frontend/src/components/canvasKit/SaveTemplateDialog.jsx`：

```jsx
import React, { useEffect, useState } from "react";
import { Form, Input, Modal } from "antd";

const TEMPLATE_ID_PATTERN = /^[\p{L}\p{N}_\-]{2,64}$/u;
const TEMPLATE_VERSION_PATTERN = /^(?!\.\.?$)[A-Za-z0-9_.\-]{1,32}$/;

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
export function bumpVersion(version) {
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
 *     props.idExtra: 模板 ID 输入框下方的补充说明。
 *     props.versionExtra: 版本输入框下方的补充说明。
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
  idExtra,
  versionExtra,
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
          extra={idExtra || "中文、字母、数字、-、_，2 到 64 个字符"}
          rules={[
            { required: true, message: "请输入模板 ID" },
            { pattern: TEMPLATE_ID_PATTERN, message: "只允许中文、字母、数字、-、_" },
            {
              validator: (_, value) =>
                value === "new"
                  ? Promise.reject(new Error("模板 ID 不能用保留字 new"))
                  : Promise.resolve(),
            },
          ]}
        >
          <Input disabled={!isNew} onChange={() => setIdTouched(true)} />
        </Form.Item>
        <Form.Item
          name="template_version"
          label="版本"
          extra={
            versionExtra ||
            (isNew ? "首次保存默认 1.0.0" : "每次保存生成新版本，旧版本不会被覆盖")
          }
          rules={[
            { required: true, message: "请输入版本" },
            { pattern: TEMPLATE_VERSION_PATTERN, message: "只允许字母、数字、.、-、_，且不能是 . 或 .." },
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

创建 `frontend/src/components/canvasKit/DevicePicker.jsx`：

```jsx
import React, { useEffect, useState } from "react";
import { Modal, Spin, Tag, Typography, message } from "antd";
import { PictureOutlined } from "@ant-design/icons";
import { fetchSmartAccessDevices } from "../../services/smartaccessCanvasApi";
import { fetchDevices, resolveDeviceImageUrl } from "../../services/deviceApi";

/**
 * 新建工作流的第一步：选设备。SmartAccess 接入和 API 接入的设备都能选，按接入方式分组。
 *
 * Args:
 *     props.open: 是否显示。
 *     props.onCancel: 取消回调。
 *     props.onConfirm: 确认回调，参数是选中的设备 candidate。
 *     props.kinds: 显示哪些接入方式，取 smartaccess、api。
 *     props.description: 弹窗顶部的说明文字。
 *
 * Returns:
 *     弹窗元素。
 */
export default function DevicePicker({
  open,
  onCancel,
  onConfirm,
  kinds = ["smartaccess", "api"],
  description = "先选一台设备，画布里的能力与参数定义来自这台设备。",
}) {
  const [smartAccessDevices, setSmartAccessDevices] = useState([]);
  const [apiDevices, setApiDevices] = useState([]);
  const [loading, setLoading] = useState(false);
  const [selectedKey, setSelectedKey] = useState("");

  const showSmartAccess = kinds.includes("smartaccess");
  const showApi = kinds.includes("api");

  useEffect(() => {
    if (!open) {
      return undefined;
    }
    let cancelled = false;
    setLoading(true);
    Promise.allSettled([fetchSmartAccessDevices(), fetchDevices({ includeSmartAccess: false })])
      .then(([saResult, apiResult]) => {
        if (cancelled) {
          return;
        }
        setSmartAccessDevices(saResult.status === "fulfilled" ? saResult.value : []);
        setApiDevices(apiResult.status === "fulfilled" ? apiResult.value : []);
        if (saResult.status === "rejected") {
          message.error("SmartAccess 设备列表加载失败");
        }
        if (apiResult.status === "rejected") {
          message.error("API 接入设备列表加载失败");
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

  const candidates = [
    ...(showSmartAccess
      ? smartAccessDevices.map((item) => ({
          kind: "smartaccess",
          key: item.device_id,
          device_id: item.device_id,
          name: item.name || item.device_id,
          image_url: item.image_url,
          node_id: item.node_id,
          anchors_revision: item.anchors_revision,
          disabled: !item.anchors_revision,
          disabledReason: "未发布锚点配置，请在站端重新发布",
        }))
      : []),
    ...(showApi
      ? apiDevices.map((item) => ({
          kind: "api",
          key: item.key,
          device_id: item.key,
          name: item.name,
          image_url: item.image_url,
          disabled: !item.enabled || item.permission !== "control",
          disabledReason: !item.enabled ? "设备未启用" : "无控制权限",
        }))
      : []),
  ];
  const selected = candidates.find((item) => item.key === selectedKey && !item.disabled) || null;

  /**
   * 渲染一组设备。
   *
   * Args:
   *     title: 分组标题。
   *     items: 设备 candidate 列表。
   *     emptyText: 没有设备时的提示。
   */
  function renderGroup(title, items, emptyText) {
    return (
      <>
        <div className="sa-canvas-picker__group-title">{title}</div>
        <div className="sa-canvas-picker__list">
          {items.length === 0 && !loading ? (
            <div className="sa-canvas-picker__empty">{emptyText}</div>
          ) : null}
          {items.map((item) => {
            const className = [
              "sa-canvas-picker__item",
              item.disabled ? "is-disabled" : "",
              selected && selected.key === item.key ? "is-selected" : "",
            ]
              .filter(Boolean)
              .join(" ");
            return (
              <div
                key={`${item.kind}:${item.key}`}
                className={className}
                onClick={() => {
                  if (!item.disabled) {
                    setSelectedKey(item.key);
                  }
                }}
              >
                <div className="sa-canvas-picker__thumb">
                  {item.image_url ? (
                    <img src={resolveDeviceImageUrl(item.image_url)} alt="" />
                  ) : (
                    <PictureOutlined />
                  )}
                </div>
                <div className="sa-canvas-picker__body">
                  <div className="sa-canvas-picker__name">{item.name}</div>
                  {item.node_id ? (
                    <div className="sa-canvas-picker__meta">执行端 {item.node_id}</div>
                  ) : null}
                  <Tag color={item.disabled ? "default" : item.kind === "api" ? "geekblue" : "blue"}>
                    {item.disabled
                      ? item.disabledReason
                      : item.kind === "api"
                        ? "API 接入"
                        : "锚点已发布"}
                  </Tag>
                </div>
              </div>
            );
          })}
        </div>
      </>
    );
  }

  return (
    <Modal
      title="选择设备"
      open={open}
      onCancel={onCancel}
      okText="开始编排"
      okButtonProps={{ disabled: !selected }}
      onOk={() => onConfirm(selected)}
      width={720}
      destroyOnClose
    >
      <Typography.Paragraph type="secondary">{description}</Typography.Paragraph>
      <Spin spinning={loading}>
        {showSmartAccess &&
          renderGroup(
            "SmartAccess 接入",
            candidates.filter((item) => item.kind === "smartaccess"),
            "还没有已发布的设备，请先在 SmartAccess 站端的设备接入页点「发布」"
          )}
        {showApi &&
          renderGroup("API 接入", candidates.filter((item) => item.kind === "api"), "没有 API 接入的设备")}
      </Spin>
    </Modal>
  );
}
```

- [ ] **Step 8: 把 SmartAccess 画布的模型改成引用内核**

把 `frontend/src/components/smartaccessCanvas/canvasModel.js` 整个文件替换成：

```js
import {
  NODE_MIME,
  applyConnection,
  applyDeletion as applyDeletionByRule,
  applySeq as applySeqByRule,
  autoLayout as autoLayoutByRule,
  canConnect,
  chainOrder as chainOrderByRule,
  graphToFlow as graphToFlowByRule,
  insertNodeAtEnd as insertNodeByRule,
  nextNodeId,
  removeNode as removeNodeByRule,
  serializeGraph as serializeGraphByRule,
} from "../canvasKit/graphRules";
import {
  CANVAS_FORMAT,
  createNodeData,
  isActionType,
} from "./nodeLibrary.js";

export { NODE_MIME };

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
export const chainOrder = (nodes, edges) => chainOrderByRule(nodes, edges, isActionType);

export { canConnect, applyConnection };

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
 *     含 nodes 与 edges 的新对象。
 */
export function insertNodeAtEnd(nodes, edges, type, position) {
  return insertNodeByRule(nodes, edges, {
    id: nextNodeId(),
    type,
    position,
    data: createNodeData(type),
  });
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
 *     含 nodes 与 edges 的新对象。
 */
export function removeNode(nodes, edges, nodeId) {
  return removeNodeByRule(nodes, edges, nodeId, isActionType);
}

/**
 * 应用一次删除操作，被删除的节点由 removeNode 接回链路。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *     deletion: React Flow 的 onBeforeDelete 入参。
 *
 * Returns:
 *     含 nodes 与 edges 的新对象。
 */
export function applyDeletion(nodes, edges, deletion) {
  return applyDeletionByRule(nodes, edges, deletion, isActionType);
}

/**
 * 按链路顺序从左到右重新排布节点。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *
 * Returns:
 *     重新排布后的节点列表。
 */
export function autoLayout(nodes, edges) {
  return autoLayoutByRule(nodes, edges, isActionType);
}

/**
 * 给链上的动作节点写入执行序号。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *
 * Returns:
 *     新的节点列表；没有任何变化时返回原数组。
 */
export function applySeq(nodes, edges) {
  return applySeqByRule(nodes, edges, isActionType);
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
  return serializeGraphByRule({
    format: CANVAS_FORMAT,
    deviceField: "device_id",
    deviceId,
    nodes,
    edges,
    isActionType,
  });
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
  return graphToFlowByRule(graph, {
    isActionType,
    prepareData: (type, data) => ({ ...createNodeData(type), ...data }),
  });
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
      position: { x: (index + 1) * 340, y: 200 },
      data: stepToNodeData(step),
    });
    edges.push({ id: `e-${previousId}-${id}`, source: previousId, target: id });
    previousId = id;
  });
  nodes.push({
    id: "end",
    type: "end",
    position: { x: (steps.length + 1) * 340, y: 200 },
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

- [ ] **Step 9: 登记SmartAccess 画布的节点**

创建 `frontend/src/components/smartaccessCanvas/saCanvasRegistry.js`：

```js
import { ACTION_GROUPS, NODE_META, describeNode, isActionType } from "./nodeLibrary";
import StepNodeForm from "./StepNodeForm";
import * as canvasModel from "./canvasModel";
import { buildInitialFlow } from "../canvasKit/graphRules";

/** SmartAccess 画布的全部节点类型，节点类型即动作。 */
export const SA_NODE_TYPES = [
  "start",
  "end",
  "click",
  "double_click",
  "type",
  "hotkey",
  "press_enter",
  "ocr",
  "wait",
];

/** 节点库面板底部的操作提示。 */
export const SA_PALETTE_HINT =
  "点击或拖入画布添加，新节点接到链路末尾；每个节点一进一出。点节点卡片展开参数，再点一次收起。";

/** SmartAccess 画布的节点登记项，键是节点类型。 */
export const saNodeMeta = Object.fromEntries(
  SA_NODE_TYPES.map((type) => [
    type,
    {
      kind: NODE_META[type].kind,
      label: NODE_META[type].label,
      color: NODE_META[type].color,
      icon: NODE_META[type].icon,
      summarize: (data, nodeType) => describeNode(nodeType, data),
      FormComponent: NODE_META[type].kind === "action" ? StepNodeForm : null,
    },
  ])
);

/**
 * 构造节点库面板的分组。
 *
 * Returns:
 *     按动作分组的节点库条目。
 */
export function buildSaPaletteGroups() {
  return ACTION_GROUPS.map((group) => ({
    key: group.key,
    label: group.label,
    color: group.color,
    items: group.items.map((type) => ({
      key: type,
      type,
      label: NODE_META[type].label,
      description: NODE_META[type].description,
      icon: NODE_META[type].icon,
    })),
  }));
}

/**
 * 构造 SmartAccess 画布的图规则。
 *
 * Args:
 *     deviceId: 设备 ID，写进画布 JSON 的 device_id。
 *
 * Returns:
 *     画布编辑器需要的图规则函数集合。
 */
export function buildSaModel(deviceId) {
  return {
    isActionType,
    canConnect: canvasModel.canConnect,
    applyConnection: canvasModel.applyConnection,
    chainOrder: canvasModel.chainOrder,
    insertNode: canvasModel.insertNodeAtEnd,
    removeNode: canvasModel.removeNode,
    applyDeletion: canvasModel.applyDeletion,
    autoLayout: canvasModel.autoLayout,
    applySeq: canvasModel.applySeq,
    serialize: (nodes, edges) => canvasModel.serializeGraph(deviceId || "", nodes, edges),
    buildInitialFlow,
    graphToFlow: canvasModel.graphToFlow,
  };
}
```

- [ ] **Step 10: 改 SmartAccess 节点表单的上下文导入**

打开 `frontend/src/components/smartaccessCanvas/StepNodeForm.jsx`，把

```js
import { useCanvasActions } from "./canvasContext";
```

改成：

```js
import { useCanvasActions } from "../canvasKit/canvasContext";
```

- [ ] **Step 11: 删除搬进内核的文件**

```bash
cd E:/github_project/SpecLabOS && git rm -q frontend/src/components/smartaccessCanvas/CanvasEditor.jsx frontend/src/components/smartaccessCanvas/StepNode.jsx frontend/src/components/smartaccessCanvas/NodePalette.jsx frontend/src/components/smartaccessCanvas/SaveTemplateDialog.jsx frontend/src/components/smartaccessCanvas/DevicePicker.jsx frontend/src/components/smartaccessCanvas/canvasContext.js frontend/src/components/smartaccessCanvas/nodeIcons.jsx
```

- [ ] **Step 12: 重写 SmartAccess 画布页**

把 `frontend/src/pages/SmartAccessCanvasPage.jsx` 整个文件替换成：

```jsx
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Alert, Button, Spin, message } from "antd";
import {
  ApartmentOutlined,
  CheckCircleOutlined,
  CompressOutlined,
  SaveOutlined,
} from "@ant-design/icons";
import CanvasEditor from "../components/canvasKit/CanvasEditor";
import CanvasNode from "../components/canvasKit/CanvasNode";
import CanvasShell from "../components/canvasKit/CanvasShell";
import DevicePicker from "../components/canvasKit/DevicePicker";
import NodePalette from "../components/canvasKit/NodePalette";
import SaveTemplateDialog from "../components/canvasKit/SaveTemplateDialog";
import { NODE_MIME, localValidate, workflowToGraph } from "../components/smartaccessCanvas/canvasModel";
import {
  SA_NODE_TYPES,
  SA_PALETTE_HINT,
  buildSaModel,
  buildSaPaletteGroups,
  saNodeMeta,
} from "../components/smartaccessCanvas/saCanvasRegistry";
import { fetchSmartAccessTemplateDetail } from "../services/smartaccessApi";
import {
  fetchSmartAccessDevice,
  saveSmartAccessCanvasTemplate,
  validateSmartAccessCanvas,
} from "../services/smartaccessCanvasApi";
import "../components/canvasKit/canvas-kit.css";

const TEMPLATES_ROUTE = "/workflows/templates";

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
  const presetDeviceId = searchParams.get("device_id") || "";
  const isCopy = searchParams.get("copy") === "1";
  const isCreating = templateIdParam === "new";

  const [loading, setLoading] = useState(!isCreating || Boolean(presetDeviceId));
  const [loadError, setLoadError] = useState("");
  const [detail, setDetail] = useState(null);
  const [title, setTitle] = useState("新建工作流");
  const [device, setDevice] = useState(null);
  const [initialGraph, setInitialGraph] = useState(null);
  const [graph, setGraph] = useState(null);
  const [serverIssues, setServerIssues] = useState([]);
  const [serverOk, setServerOk] = useState(null);
  const [unsupported, setUnsupported] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(isCreating && !presetDeviceId);
  const [saveOpen, setSaveOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const editorRef = useRef(null);

  const editable = !unsupported && (isCreating || isCopy || mode === "edit");
  const deviceId = device?.device_id || "";
  const model = useMemo(() => buildSaModel(deviceId), [deviceId]);
  const nodeTypes = useMemo(
    () => Object.fromEntries(SA_NODE_TYPES.map((type) => [type, CanvasNode])),
    []
  );
  const paletteGroups = useMemo(() => buildSaPaletteGroups(), []);
  const contextValue = useMemo(
    () => ({
      anchors: device?.anchors || null,
      viewImages: device?.view_images || {},
      getNodeMeta: (type) => saNodeMeta[type],
    }),
    [device]
  );

  useEffect(() => {
    if (!isCreating) {
      return undefined;
    }
    let cancelled = false;
    if (presetDeviceId) {
      setLoading(true);
      fetchSmartAccessDevice(presetDeviceId)
        .then((deviceData) => {
          if (cancelled) {
            return;
          }
          setDevice(deviceData);
          setInitialGraph(null);
          setLoadError("");
        })
        .catch(() => {
          if (!cancelled) {
            setPickerOpen(true);
          }
        })
        .finally(() => {
          if (!cancelled) {
            setLoading(false);
          }
        });
    }
    return () => {
      cancelled = true;
    };
  }, [isCreating, presetDeviceId]);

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
   *     candidate: 选中的设备，带 device_id。
   */
  function handleDeviceChosen(candidate) {
    setPickerOpen(false);
    setLoading(true);
    fetchSmartAccessDevice(candidate.device_id)
      .then((deviceData) => {
        setDevice(deviceData);
        setInitialGraph(null);
        setLoadError("");
      })
      .catch((error) => {
        message.error(errorText(error, "设备详情加载失败"));
        setPickerOpen(true);
      })
      .finally(() => {
        setLoading(false);
      });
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

  /** 点「保存」：先校验，通过后才弹出保存窗口。 */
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
      const base = `/smartaccess-canvas/${encodeURIComponent(saved.template_id)}/${encodeURIComponent(saved.template_version)}`;
      navigate(`${base}/edit?source_device_id=${encodeURIComponent(saved.source_device_id || "")}`, {
        replace: true,
      });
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

  /** 从只读视图进入另存为云端副本。 */
  function startCopy() {
    const base = `/smartaccess-canvas/${encodeURIComponent(detail.template_id)}/${encodeURIComponent(detail.template_version)}`;
    navigate(`${base}/edit?source_device_id=${encodeURIComponent(detail.source_device_id || "")}&copy=1`);
  }

  const editorKey = `${templateIdParam}:${versionParam}:${deviceId}`;

  const badge = detail ? (
    <span
      className="sa-canvas-header__badge"
      title={`${detail.template_id}@${detail.template_version}`}
    >
      {detail.template_id}@{detail.template_version}
    </span>
  ) : editable ? (
    <span className="sa-canvas-header__badge is-draft">未保存</span>
  ) : null;

  const validationText = structureIssue
    ? structureIssue.message
    : issues.length
      ? `${issues.length} 个配置问题，点此定位到问题节点`
      : serverOk
        ? "校验通过"
        : serverOk === false
          ? "服务端校验未通过，请重试"
          : "链路完整，点「校验」按设备锚点检查";
  const validation =
    editable && device && graph
      ? {
          status: issues.length ? "issues" : serverOk ? "ok" : "pending",
          text: validationText,
          onClick: () => {
            const target = issues.find((issue) => issue.node_id);
            if (target) {
              editorRef.current?.focusNode(target.node_id);
            }
          },
        }
      : null;

  return (
    <CanvasShell
      onBack={() => navigate(TEMPLATES_ROUTE)}
      crumb="工作流中心 / SmartAccess 画板"
      badge={badge}
      title={title}
      meta={device ? `设备：${device.name || device.device_id}` : null}
      toolbar={
        <>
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
          {editable && <Button onClick={() => navigate(TEMPLATES_ROUTE)}>取消</Button>}
          {editable && (
            <Button type="primary" icon={<SaveOutlined />} onClick={handleSaveClick}>
              保存
            </Button>
          )}
        </>
      }
      alert={
        unsupported ? (
          <Alert
            type="warning"
            showIcon
            style={{ borderRadius: 0 }}
            message="该模板含有画布无法表达的内容，这里只是简化展示，不能另存为云端副本。"
          />
        ) : null
      }
      palette={
        editable && device ? (
          <NodePalette
            groups={paletteGroups}
            hint={SA_PALETTE_HINT}
            onAdd={(item) => editorRef.current?.addNode(item.type)}
            onDragStart={(event, item) => {
              event.dataTransfer.setData(NODE_MIME, item.type);
              event.dataTransfer.effectAllowed = "move";
            }}
          />
        ) : null
      }
      validation={validation}
    >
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
          nodeTypes={nodeTypes}
          nodeMeta={saNodeMeta}
          model={model}
          initialGraph={initialGraph}
          readOnly={!editable}
          contextValue={contextValue}
          issues={issues}
          onChange={handleGraphChange}
        />
      ) : null}
      <DevicePicker
        open={pickerOpen}
        kinds={["smartaccess"]}
        description="先选一台设备，画布里的视图与锚点来自它在站端发布的锚点配置。"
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
    </CanvasShell>
  );
}
```

两个弹窗组件放在画布旁边即可，它们由 antd 渲染到页面顶层，不受外壳布局影响。

- [ ] **Step 13: 构建检查**

Run: `cd E:/github_project/SpecLabOS/frontend && npm run build`
Expected: 最后一行是 `✓ built in …`，没有 `error`，也没有报找不到模块。

- [ ] **Step 14: 提交**

```bash
cd E:/github_project/SpecLabOS && git add frontend/src/components/canvasKit frontend/src/components/smartaccessCanvas frontend/src/pages/SmartAccessCanvasPage.jsx frontend/src/styles
git commit -m "抽出通用画布内核，SmartAccess 画布改用内核" -m "- 外壳、编辑器、节点卡片、节点库、保存弹窗、选设备窗口与单链规则搬进 canvasKit
- SmartAccess 画布登记自己的七种动作节点，外观和行为不变
- 支持用 device_id 参数预选设备，返回指向统一的工作流模板列表"
```

---
### Task 14: 前端接口层与按参数定义渲染的表单

**Files:**
- Create: `frontend/src/services/deviceCanvasApi.js`
- Create: `frontend/src/services/workflowTemplateApi.js`
- Modify: `frontend/src/services/workflowApi.js`（文件末尾追加三个函数）
- Create: `frontend/src/components/deviceCanvas/valueUtils.js`
- Create: `frontend/src/components/deviceCanvas/ReferenceInput.jsx`
- Create: `frontend/src/components/deviceCanvas/SchemaFields.jsx`
- Create: `frontend/src/components/deviceCanvas/device-canvas.css`

**Interfaces:**
- Consumes: `services/http.js` 的 `http`。
- Produces:
  - `fetchDeviceCatalog(deviceKey)`、`validateDeviceCanvas(deviceKey, graph)`、`saveDeviceCanvasTemplate(payload)`。
  - `fetchWorkflowTemplates(filters)`、`fetchWorkflowTemplateDetail(templateId, templateVersion)`、`deleteWorkflowTemplate(templateId, templateVersion)`。
  - `createWorkflowRun({ template_id, template_version, runtime_inputs })`、`bindRunDataFile(runId, fileId)`、`unbindRunDataFile(runId, fileId)`。
  - `valueUtils.js`：`joinPath(prefix, key)`、`getPath(value, key)`、`setPath(value, path, next)`（不改原对象，`next` 为 `undefined` 时删掉该键）。
  - `SchemaFields`：props `schema`、`value`、`onChange(path, value)`、`disabled`、`references`、`overrides`、`depth`。同时导出 `JsonField`（props `value`、`onChange`、`disabled`、`placeholder`、`rows`）与 `Field`（props `label`、`required`、`description`、`children`）。
  - `ReferenceInput`：props `kind`（`text` 或 `number`）、`value`、`onChange`、`disabled`、`references`、`min`、`max`、`placeholder`。`references` 每项形如 `{ stepId, title, insert }`。

- [ ] **Step 1: 新建接口层**

创建 `frontend/src/services/deviceCanvasApi.js`：

```js
import { http } from "./http";

/**
 * 读取设备的画布能力目录。
 *
 * Args:
 *     deviceKey: 设备唯一标识。
 *
 * Returns:
 *     设备能力目录，含能力、任务类型与目录版本。
 */
export async function fetchDeviceCatalog(deviceKey) {
  const response = await http.get(`/api/devices/${encodeURIComponent(deviceKey)}/catalog`);
  return response.data;
}

/**
 * 校验 API 设备画布，不落库。
 *
 * Args:
 *     deviceKey: 画布所属的设备。
 *     graph: 画布 JSON。
 *
 * Returns:
 *     校验结果 { ok, issues }。
 */
export async function validateDeviceCanvas(deviceKey, graph) {
  const response = await http.post("/api/workflow-canvas/validate", {
    device_key: deviceKey,
    graph,
  });
  return response.data;
}

/**
 * 校验并把 API 设备画布保存为新的模板版本。
 *
 * Args:
 *     payload: { template_id, template_version, device_key, name, remark, graph }。
 *
 * Returns:
 *     入库后的模板详情。
 */
export async function saveDeviceCanvasTemplate(payload) {
  const response = await http.post("/api/workflow-canvas/save", payload);
  return response.data;
}
```

创建 `frontend/src/services/workflowTemplateApi.js`：

```js
import { http } from "./http";

/**
 * 读取统一的工作流模板列表。
 *
 * Args:
 *     filters: 筛选条件，keyword、access_type、source；取 all 或留空表示不过滤。
 *
 * Returns:
 *     模板列表，API 模板与 SmartAccess 模板都在里面。
 */
export async function fetchWorkflowTemplates(filters = {}) {
  const response = await http.get("/api/workflow-templates", {
    params: {
      keyword: filters.keyword || undefined,
      access_type:
        filters.access_type && filters.access_type !== "all"
          ? filters.access_type
          : undefined,
      source: filters.source && filters.source !== "all" ? filters.source : undefined,
    },
  });
  return response.data.items || [];
}

/**
 * 读取 API 模板详情。
 *
 * Args:
 *     templateId: 模板 ID。
 *     templateVersion: 模板版本。
 *
 * Returns:
 *     含画布布局、工作流步骤与运行时输入键的模板详情。
 */
export async function fetchWorkflowTemplateDetail(templateId, templateVersion) {
  const response = await http.get(
    `/api/workflow-templates/${encodeURIComponent(templateId)}/versions/${encodeURIComponent(templateVersion)}`
  );
  return response.data;
}

/**
 * 删除 API 模板版本。
 *
 * Args:
 *     templateId: 模板 ID。
 *     templateVersion: 模板版本。
 *
 * Returns:
 *     接口返回的结果。
 */
export async function deleteWorkflowTemplate(templateId, templateVersion) {
  const response = await http.delete(
    `/api/workflow-templates/${encodeURIComponent(templateId)}/versions/${encodeURIComponent(templateVersion)}`
  );
  return response.data;
}
```

- [ ] **Step 2: 给工作流接口层补三个函数**

在 `frontend/src/services/workflowApi.js` 的文件末尾追加：

```js

/**
 * 基于工作流模板创建一次运行。
 *
 * Args:
 *     payload: { template_id, template_version, runtime_inputs }。
 *
 * Returns:
 *     { run_id, status }。
 */
export async function createWorkflowRun({
  template_id,
  template_version,
  runtime_inputs = {},
}) {
  const response = await http.post("/api/workflow-runs", {
    template_id,
    template_version,
    runtime_inputs,
  });
  return response.data;
}

/**
 * 把数据文件绑定到任务运行。
 *
 * Args:
 *     runId: 运行编号。
 *     fileId: 数据文件 ID。
 *
 * Returns:
 *     绑定后的文件信息。
 */
export async function bindRunDataFile(runId, fileId) {
  const response = await http.post(`/api/workflow-runs/${runId}/data-bindings`, {
    file_id: fileId,
  });
  return response.data;
}

/**
 * 解除数据文件与任务运行的绑定。
 *
 * Args:
 *     runId: 运行编号。
 *     fileId: 数据文件 ID。
 *
 * Returns:
 *     解绑后的文件信息。
 */
export async function unbindRunDataFile(runId, fileId) {
  const response = await http.delete(
    `/api/workflow-runs/${runId}/data-bindings/${fileId}`
  );
  return response.data;
}
```

- [ ] **Step 3: 新建参数路径工具**

创建 `frontend/src/components/deviceCanvas/valueUtils.js`：

```js
/**
 * 拼接参数路径。
 *
 * Args:
 *     prefix: 已有的路径前缀，根级字段为空串。
 *     key: 当前字段名。
 *
 * Returns:
 *     完整的参数路径，如 params.sample_name。
 */
export function joinPath(prefix, key) {
  return prefix ? `${prefix}.${key}` : String(key);
}

/**
 * 读取对象上的一个字段。
 *
 * Args:
 *     value: 参数对象。
 *     key: 字段名。
 *
 * Returns:
 *     字段值；对象为空时返回 undefined。
 */
export function getPath(value, key) {
  if (value === undefined || value === null) {
    return undefined;
  }
  return value[key];
}

/**
 * 设置参数路径上的值，不修改原对象。
 *
 * Args:
 *     value: 原参数对象。
 *     path: 参数路径，用点号分隔。
 *     next: 新值；传 undefined 表示删掉这个字段。
 *
 * Returns:
 *     新的参数对象。
 */
export function setPath(value, path, next) {
  const root = { ...(value || {}) };
  const tokens = String(path).split(".");
  if (next === undefined) {
    omitPath(root, tokens);
  } else {
    assignPath(root, tokens, next);
  }
  return root;
}

function assignPath(target, tokens, next) {
  const [head, ...rest] = tokens;
  if (!rest.length) {
    target[head] = next;
    return;
  }
  const child = target[head];
  const isPlainObject =
    child !== null && typeof child === "object" && !Array.isArray(child);
  target[head] = isPlainObject ? { ...child } : {};
  assignPath(target[head], rest, next);
}

function omitPath(target, tokens) {
  const [head, ...rest] = tokens;
  if (!rest.length) {
    delete target[head];
    return;
  }
  if (target[head] !== null && typeof target[head] === "object") {
    const child = { ...target[head] };
    omitPath(child, rest);
    target[head] = child;
  }
}
```

- [ ] **Step 4: 新建可插入引用的输入框**

创建 `frontend/src/components/deviceCanvas/ReferenceInput.jsx`：

```jsx
import React from "react";
import { Button, Dropdown, Input, InputNumber } from "antd";

const FULL_WIDTH = { width: "100%" };

/**
 * 可插入参数引用的输入框。字符串用文本框；数字先用数字框，值一旦是引用就切成文本框，
 * 这样引用前序步骤结果的情况不会被数字框拦住。
 *
 * Args:
 *     props.kind: text 或 number。
 *     props.value: 当前值。
 *     props.onChange: 值变化回调。
 *     props.disabled: 只读时为 true。
 *     props.references: 可引用的前序步骤，每项含 stepId、title、insert。
 *     props.min: 数字下限。
 *     props.max: 数字上限。
 *     props.placeholder: 占位提示。
 *
 * Returns:
 *     输入框元素；有可引用的步骤时右侧带「引用」按钮。
 */
export default function ReferenceInput({
  kind = "text",
  value,
  onChange,
  disabled = false,
  references = [],
  min,
  max,
  placeholder,
}) {
  const isReference = typeof value === "string" && value.includes("${");
  const numeric = kind === "number" && !isReference;
  const menuItems = references.map((item) => ({
    key: item.stepId,
    label: `${item.stepId} · ${item.title}`,
  }));

  const control = numeric ? (
    <InputNumber
      size="small"
      disabled={disabled}
      style={FULL_WIDTH}
      value={value}
      min={min}
      max={max}
      placeholder={placeholder}
      onChange={(next) => onChange(next)}
    />
  ) : (
    <Input
      size="small"
      disabled={disabled}
      style={FULL_WIDTH}
      value={value ?? ""}
      placeholder={placeholder}
      allowClear
      onChange={(event) => onChange(event.target.value)}
    />
  );

  if (disabled || !menuItems.length) {
    return control;
  }

  return (
    <div className="dc-ref-input">
      {control}
      <Dropdown
        menu={{
          items: menuItems,
          onClick: ({ key }) => {
            const item = references.find((entry) => entry.stepId === key);
            if (!item) {
              return;
            }
            const base = value === undefined || value === null ? "" : String(value);
            onChange(`${base}${item.insert}`);
          },
        }}
        trigger={["click"]}
      >
        <Button size="small" className="dc-ref-input__btn" title="引用前序步骤的结果">
          引用
        </Button>
      </Dropdown>
    </div>
  );
}
```

- [ ] **Step 5: 新建按参数定义渲染的表单**

创建 `frontend/src/components/deviceCanvas/SchemaFields.jsx`：

```jsx
import React, { useEffect, useRef, useState } from "react";
import { Input, Select, Switch, Tooltip } from "antd";
import { getPath, joinPath } from "./valueUtils";
import ReferenceInput from "./ReferenceInput";

/** 对象最多嵌套的层数：根、一层、二层；更深的改用 JSON 输入。 */
const MAX_OBJECT_DEPTH = 2;
const FULL_WIDTH = { width: "100%" };

/**
 * 把值转成 JSON 文本；空值返回空串，字符串原样返回。
 *
 * Args:
 *     value: 任意参数值。
 *
 * Returns:
 *     文本框里显示的文本。
 */
function stringify(value) {
  if (value === undefined || value === null || value === "") {
    return "";
  }
  return typeof value === "string" ? value : JSON.stringify(value, null, 2);
}

/**
 * JSON 文本框：失焦时解析，解析成功才把值写回，解析失败标红并保留输入。
 *
 * Args:
 *     props.value: 当前值。
 *     props.onChange: 值变化回调。
 *     props.disabled: 只读时为 true。
 *     props.placeholder: 占位提示。
 *     props.rows: 行数，默认 3。
 *
 * Returns:
 *     JSON 文本框元素。
 */
export function JsonField({ value, onChange, disabled = false, placeholder = "输入 JSON", rows = 3 }) {
  const [text, setText] = useState(() => stringify(value));
  const [invalid, setInvalid] = useState(false);
  const lastEmitted = useRef(undefined);

  useEffect(() => {
    // 外部改了值才同步到文本框；自己刚写回的不覆盖，避免打断输入。
    const nextText = stringify(value);
    if (nextText !== lastEmitted.current) {
      setText(nextText);
      setInvalid(false);
    }
  }, [value]);

  /** 失焦时解析文本。 */
  function handleBlur() {
    const trimmed = text.trim();
    if (!trimmed) {
      lastEmitted.current = "";
      onChange(undefined);
      setInvalid(false);
      return;
    }
    try {
      const parsed = JSON.parse(trimmed);
      lastEmitted.current = stringify(parsed);
      onChange(parsed);
      setInvalid(false);
    } catch (error) {
      setInvalid(true);
    }
  }

  return (
    <Input.TextArea
      size="small"
      rows={rows}
      disabled={disabled}
      value={text}
      placeholder={placeholder}
      status={invalid ? "error" : undefined}
      onChange={(event) => setText(event.target.value)}
      onBlur={handleBlur}
    />
  );
}

/**
 * 表单的一行：左侧字段名，右侧控件。
 *
 * Args:
 *     props.label: 字段名。
 *     props.required: 必填时为 true，字段名前标红。
 *     props.description: 字段说明，悬停显示。
 *     props.children: 控件。
 *
 * Returns:
 *     一行表单。
 */
export function Field({ label, required, description, children }) {
  return (
    <div className="sa-canvas-field">
      <span className="sa-canvas-field__label">
        {required ? <span className="dc-required">*</span> : null}
        <Tooltip title={description}>{label}</Tooltip>
      </span>
      <span className="sa-canvas-field__control">{children}</span>
    </div>
  );
}

/**
 * 按参数定义选控件：枚举用下拉，布尔用开关，数字与字符串用可引用的输入框，
 * 基本类型数组用标签输入，对象在深度允许时递归渲染，其余用 JSON 文本框。
 *
 * Args:
 *     definition: 字段的 JSON Schema。
 *     current: 当前值。
 *     setValue: 写值的函数。
 *     context: 渲染所需的上下文，含 disabled、references、overrides、onChange、depth、path、required。
 *
 * Returns:
 *     控件元素。
 */
function renderControl(definition, current, setValue, context) {
  const { disabled, references } = context;
  if (Array.isArray(definition.enum)) {
    return (
      <Select
        size="small"
        disabled={disabled}
        style={FULL_WIDTH}
        value={current}
        allowClear={!context.required}
        options={definition.enum.map((option) => ({ value: option, label: String(option) }))}
        onChange={(next) => setValue(next)}
      />
    );
  }
  switch (definition.type) {
    case "boolean":
      return (
        <Switch
          size="small"
          disabled={disabled}
          checked={Boolean(current)}
          onChange={(next) => setValue(next)}
        />
      );
    case "number":
    case "integer":
      return (
        <ReferenceInput
          kind="number"
          value={current}
          onChange={setValue}
          disabled={disabled}
          references={references}
          min={definition.minimum}
          max={definition.maximum}
        />
      );
    case "string":
      return (
        <ReferenceInput
          kind="text"
          value={current}
          onChange={setValue}
          disabled={disabled}
          references={references}
          placeholder={definition.description}
        />
      );
    case "array": {
      const itemType = definition.items?.type;
      const items = Array.isArray(current) ? current : [];
      if (itemType === "string") {
        return (
          <Select
            mode="tags"
            size="small"
            disabled={disabled}
            style={FULL_WIDTH}
            value={items}
            onChange={(next) => setValue(next)}
          />
        );
      }
      if (itemType === "number" || itemType === "integer") {
        return (
          <Select
            mode="tags"
            size="small"
            disabled={disabled}
            style={FULL_WIDTH}
            value={items.map(String)}
            onChange={(next) =>
              setValue(
                next.map((item) =>
                  item.trim() !== "" && !Number.isNaN(Number(item)) ? Number(item) : item
                )
              )
            }
          />
        );
      }
      return <JsonField value={current} onChange={setValue} disabled={disabled} />;
    }
    case "object":
      if (context.depth < MAX_OBJECT_DEPTH) {
        const objectValue =
          current !== null && typeof current === "object" && !Array.isArray(current)
            ? current
            : {};
        return (
          <div className="dc-nested" style={FULL_WIDTH}>
            <SchemaFields
              schema={definition}
              value={objectValue}
              onChange={(childPath, next) =>
                context.onChange(`${context.path}.${childPath}`, next)
              }
              disabled={disabled}
              references={references}
              depth={context.depth + 1}
            />
          </div>
        );
      }
      return <JsonField value={current} onChange={setValue} disabled={disabled} />;
    default:
      return <JsonField value={current} onChange={setValue} disabled={disabled} />;
  }
}

/**
 * 按 JSON Schema 渲染参数表单。
 *
 * Args:
 *     props.schema: JSON Schema，类型为 object。
 *     props.value: 当前参数对象。
 *     props.onChange: 参数变化回调，参数是（参数路径，新值）。
 *     props.disabled: 只读时为 true。
 *     props.references: 可引用的前序步骤；为空时不显示引用按钮。
 *     props.overrides: 按参数路径覆盖渲染的组件映射，键是根级参数路径。
 *     props.depth: 当前嵌套深度，由递归渲染时传入。
 *
 * Returns:
 *     表单元素。
 */
export default function SchemaFields({
  schema,
  value,
  onChange,
  disabled = false,
  references = [],
  overrides = {},
  depth = 0,
}) {
  const properties = schema?.properties || {};
  const required = new Set(schema?.required || []);
  const entries = Object.entries(properties);

  if (!entries.length) {
    return <div className="dc-hint">{schema?.description || "这一项没有需要填写的字段"}</div>;
  }

  return (
    <>
      {entries.map(([name, definition]) => {
        const path = joinPath("", name);
        const current = getPath(value, name);
        const isRequired = required.has(name);
        const setValue = (next) => onChange(path, next);
        const Override = overrides[path];
        return (
          <Field
            key={path}
            label={name}
            required={isRequired}
            description={definition.description}
          >
            {Override ? (
              <Override value={current} onChange={setValue} disabled={disabled} />
            ) : (
              renderControl(definition, current, setValue, {
                disabled,
                references,
                onChange,
                depth,
                path,
                required: isRequired,
              })
            )}
          </Field>
        );
      })}
    </>
  );
}
```

- [ ] **Step 6: 新建样式**

创建 `frontend/src/components/deviceCanvas/device-canvas.css`：

```css
/* API 设备画布：按参数定义渲染的表单 */
.dc-required {
  color: #ff4d4f;
  margin-right: 2px;
}

.dc-hint {
  padding: 4px 0;
  font-size: 12px;
  color: rgba(0, 0, 0, 0.45);
}

.dc-group-title {
  margin: 8px 0 4px;
  font-size: 12px;
  font-weight: 600;
  color: rgba(0, 0, 0, 0.88);
}

.dc-nested {
  padding: 8px 10px;
  border: 1px solid #e5e9f2;
  border-radius: 8px;
  background: #fafbfd;
}

.dc-ref-input {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
}

.dc-ref-input__btn {
  flex: none;
}

.dc-canvas-alert {
  border-radius: 0;
}
```

- [ ] **Step 7: 构建检查**

Run: `cd E:/github_project/SpecLabOS/frontend && npm run build`
Expected: 最后一行是 `✓ built in …`，没有 `error`。

- [ ] **Step 8: 提交**

```bash
cd E:/github_project/SpecLabOS && git add frontend/src/services/deviceCanvasApi.js frontend/src/services/workflowTemplateApi.js frontend/src/services/workflowApi.js frontend/src/components/deviceCanvas
git commit -m "新增画布与模板接口层、按参数定义渲染的表单" -m "- 设备能力目录、画布校验与保存、统一模板列表、基于模板创建运行、数据绑定接口
- JSON Schema 转表单控件，支持枚举、数字、布尔、数组与两层嵌套对象
- 字符串与数字输入框可插入对前序步骤结果的引用"
```

---

### Task 15: API 设备画布

**Files:**
- Create: `frontend/src/components/deviceCanvas/deviceCanvasNodes.js`
- Create: `frontend/src/components/deviceCanvas/deviceCanvasModel.js`
- Create: `frontend/src/components/deviceCanvas/deviceCanvasRegistry.js`
- Create: `frontend/src/components/deviceCanvas/CapabilityNodeForm.jsx`
- Create: `frontend/src/components/deviceCanvas/RamanCaptureField.jsx`
- Create: `frontend/src/pages/DeviceCanvasPage.jsx`
- Modify: `frontend/src/router.jsx`（加一条路由）

**Interfaces:**
- Consumes: Task 13 的内核；Task 14 的 `SchemaFields`、`JsonField`、`Field`、`setPath`、接口层。
- Produces:
  - `deviceCanvasNodes.js`：`DEVICE_CANVAS_FORMAT`、`KIND_COLORS`、`WAIT_SECONDS_DEFAULT`、`actionSuffix(actionKey)`、`findAction(catalog, actionKey)`、`findTaskType(catalog, taskType)`、`isTaskNode(catalog, data)`、`buildPaletteGroups(catalog)`、`createCapabilitySummarizer(catalog)`。
  - `deviceCanvasModel.js`：`isDeviceActionType(type)`、`nextStepNumber(nodes)`、`createDeviceCanvasModel(deviceKey)`、`localValidate(nodes, edges, catalog)`。
  - `deviceCanvasRegistry.js`：`DEVICE_NODE_TYPES`、`buildDeviceNodeMeta(catalog)`。
  - 路由 `/device-canvas/:templateId/:version?/:mode?`，`templateId` 为 `new` 表示新建，可带 `?device_key=` 预选设备。

- [ ] **Step 1: 新建节点库定义**

创建 `frontend/src/components/deviceCanvas/deviceCanvasNodes.js`：

```js
/** API 设备画布的格式标识。 */
export const DEVICE_CANVAS_FORMAT = "device-canvas/v1";

/** 各分组的强调色。 */
export const KIND_COLORS = {
  legacy: "#0d4f8c",
  task: "#0d4f8c",
  control: "#c2410c",
  query: "#6d28d9",
  wait: "#0f766e",
};

/** 等待节点的默认等待时长（秒）。 */
export const WAIT_SECONDS_DEFAULT = 10;

const CONTROL_SUFFIXES = ["task_start", "task_pause", "task_resume", "task_stop"];
const QUERY_SUFFIXES = ["task_status", "task_results", "task_files", "device_status"];
/** 设备信息里的动作声明与能力键最后一段的对应关系。 */
const SUPPORTED_ACTION_BY_SUFFIX = {
  task_start: "task.start",
  task_pause: "task.pause",
  task_resume: "task.resume",
  task_stop: "task.stop",
};

/**
 * 取能力键的最后一段。
 *
 * Args:
 *     actionKey: 能力键，如 demo.task_create。
 *
 * Returns:
 *     标准动作名，如 task_create。
 */
export function actionSuffix(actionKey) {
  return String(actionKey || "").split(".").pop();
}

/**
 * 在能力目录里找一个动作。
 *
 * Args:
 *     catalog: 设备能力目录。
 *     actionKey: 能力键。
 *
 * Returns:
 *     动作定义；找不到时为 null。
 */
export function findAction(catalog, actionKey) {
  return (catalog?.actions || []).find((item) => item.action_key === actionKey) || null;
}

/**
 * 在能力目录里找一个任务类型。
 *
 * Args:
 *     catalog: 设备能力目录。
 *     taskType: 任务类型标识。
 *
 * Returns:
 *     任务类型定义；找不到时为 null。
 */
export function findTaskType(catalog, taskType) {
  return (catalog?.task_types || []).find((item) => item.task_type === taskType) || null;
}

/**
 * 判断节点是不是标准设备的任务节点。
 *
 * Args:
 *     catalog: 设备能力目录。
 *     data: 节点数据。
 *
 * Returns:
 *     设备是标准接口设备且动作是下发任务时为 true。
 */
export function isTaskNode(catalog, data) {
  return Boolean(catalog?.standard) && actionSuffix(data?.actionKey) === "task_create";
}

/**
 * 取参数定义里带默认值的字段。
 *
 * Args:
 *     schema: JSON Schema。
 *
 * Returns:
 *     默认值组成的对象。
 */
function schemaDefaults(schema) {
  const defaults = {};
  Object.entries(schema?.properties || {}).forEach(([name, definition]) => {
    if (definition.default !== undefined) {
      defaults[name] = definition.default;
    }
  });
  return defaults;
}

function createCapabilityData(catalog, action, displayName, params) {
  return {
    deviceKey: catalog?.device_key || "",
    actionKey: action?.action_key || "",
    displayName,
    params,
    description: "",
  };
}

function createTaskData(catalog, action, taskType) {
  return createCapabilityData(
    catalog,
    action,
    taskType?.name || taskType?.task_type || action?.name || "下发任务",
    {
      task_type: taskType?.task_type || "",
      params: schemaDefaults(taskType?.params_schema),
      auto_start: true,
      wait_until_done: true,
      poll_interval_seconds: 5,
      timeout_seconds: 3600,
      stop_on_timeout: true,
    }
  );
}

function actionItem(catalog, action, icon, color) {
  return {
    key: action.action_key,
    type: "capability",
    data: createCapabilityData(
      catalog,
      action,
      action.name,
      schemaDefaults(action.parameter_schema)
    ),
    label: action.name,
    description: action.description || action.action_key,
    icon,
    color,
  };
}

/**
 * 按能力键的最后一段找一个动作。
 *
 * Args:
 *     catalog: 设备能力目录。
 *     suffix: 标准动作名。
 *
 * Returns:
 *     动作定义；找不到时为 null。
 */
function findBySuffix(catalog, suffix) {
  return (
    (catalog?.actions || []).find(
      (item) => actionSuffix(item.action_key) === suffix
    ) || null
  );
}

function buildControlItems(catalog) {
  return CONTROL_SUFFIXES.filter((suffix) =>
    (catalog.supported_actions || []).includes(SUPPORTED_ACTION_BY_SUFFIX[suffix])
  )
    .map((suffix) => findBySuffix(catalog, suffix))
    .filter(Boolean)
    .map((action) => actionItem(catalog, action, "control", KIND_COLORS.control));
}

function buildQueryItems(catalog) {
  return QUERY_SUFFIXES.map((suffix) => findBySuffix(catalog, suffix))
    .filter(Boolean)
    .map((action) => actionItem(catalog, action, "query", KIND_COLORS.query));
}

/**
 * 按设备能力目录构造节点库的分组。
 *
 * 历史接口设备只有一组「设备能力」；标准接口设备分任务、控制、查询三组，
 * 任务组里每个任务类型一个节点。两种设备都另有一个「等待」节点。
 *
 * Args:
 *     catalog: 设备能力目录。
 *
 * Returns:
 *     节点库分组列表，空分组不返回。
 */
export function buildPaletteGroups(catalog) {
  const groups = [];
  if (catalog?.standard) {
    const createAction = findBySuffix(catalog, "task_create");
    const taskItems = (catalog.task_types || []).map((taskType) => ({
      key: `task:${taskType.task_type}`,
      type: "capability",
      data: createTaskData(catalog, createAction, taskType),
      label: taskType.name || taskType.task_type,
      description: "下发任务，默认等到完成再继续",
      icon: "task",
      color: KIND_COLORS.task,
    }));
    if (!taskItems.length && createAction) {
      taskItems.push({
        key: "task:create",
        type: "capability",
        data: createTaskData(catalog, createAction, null),
        label: createAction.name,
        description: "设备信息暂不可用，任务类型与参数手填",
        icon: "task",
        color: KIND_COLORS.task,
      });
    }
    groups.push({ key: "task", label: "任务", color: KIND_COLORS.task, items: taskItems });
    groups.push({
      key: "control",
      label: "控制",
      color: KIND_COLORS.control,
      items: buildControlItems(catalog),
    });
    groups.push({
      key: "query",
      label: "查询",
      color: KIND_COLORS.query,
      items: buildQueryItems(catalog),
    });
  } else {
    groups.push({
      key: "legacy",
      label: "设备能力",
      color: KIND_COLORS.legacy,
      items: (catalog?.actions || []).map((action) =>
        actionItem(catalog, action, "capability", KIND_COLORS.legacy)
      ),
    });
  }
  groups.push({
    key: "wait",
    label: "等待",
    color: KIND_COLORS.wait,
    items: [
      {
        key: "wait",
        type: "wait",
        data: { waitSeconds: WAIT_SECONDS_DEFAULT },
        label: "等待",
        description: "固定等待一段时间",
        icon: "wait",
        color: KIND_COLORS.wait,
      },
    ],
  });
  return groups.filter((group) => group.items.length);
}

/**
 * 把参数值压成卡片上能放下的一段文本。
 *
 * Args:
 *     value: 参数值。
 *
 * Returns:
 *     一行文本。
 */
function formatValue(value) {
  if (Array.isArray(value)) {
    return "[…]";
  }
  if (value !== null && typeof value === "object") {
    return "{…}";
  }
  if (typeof value === "boolean") {
    return value ? "是" : "否";
  }
  return String(value);
}

/**
 * 构造能力节点卡片的标题与参数摘要。
 *
 * Args:
 *     catalog: 设备能力目录。
 *
 * Returns:
 *     摘要函数，入参是节点数据，返回 { title, detail }。
 */
export function createCapabilitySummarizer(catalog) {
  return (data) => {
    const actionKey = data?.actionKey || "";
    const title =
      data?.displayName || findAction(catalog, actionKey)?.name || "未选择动作";
    const params = data?.params || {};
    if (isTaskNode(catalog, data)) {
      const taskType = findTaskType(catalog, params.task_type);
      return {
        title,
        detail: [
          taskType?.name || params.task_type || "未选任务类型",
          params.wait_until_done === false ? "仅创建" : "等待完成",
        ].join(" · "),
      };
    }
    if (catalog?.standard) {
      return {
        title,
        detail: params.task_id ? `任务 ${params.task_id}` : "",
      };
    }
    const entries = Object.entries(params).filter(
      ([, value]) => value !== undefined && value !== null && value !== ""
    );
    return {
      title,
      detail:
        entries
          .slice(0, 2)
          .map(([key, value]) => `${key}=${formatValue(value)}`)
          .join(" · ") || actionKey,
    };
  };
}
```

- [ ] **Step 2: 新建画布模型**

创建 `frontend/src/components/deviceCanvas/deviceCanvasModel.js`：

```js
import * as kit from "../canvasKit/graphRules";
import { DEVICE_CANVAS_FORMAT, findAction, isTaskNode } from "./deviceCanvasNodes";

/** 等待时长的上限（秒）。 */
export const MAX_WAIT_SECONDS = 86400;

/**
 * 判断节点类型是否为 API 设备画布的动作节点。
 *
 * Args:
 *     type: 节点类型。
 *
 * Returns:
 *     是能力节点或等待节点时为 true。
 */
export function isDeviceActionType(type) {
  return type === "capability" || type === "wait";
}

/**
 * 计算下一个步骤编号：已有编号的最大值加一，删掉的编号不复用。
 *
 * Args:
 *     nodes: 画布节点列表。
 *
 * Returns:
 *     下一个步骤编号。
 */
export function nextStepNumber(nodes) {
  let max = 0;
  (nodes || []).forEach((node) => {
    const match = /^step-(\d+)$/.exec(node.id || "");
    if (match) {
      max = Math.max(max, Number(match[1]));
    }
  });
  return max + 1;
}

/**
 * 构造 API 设备画布的图规则。节点 ID 就是步骤 ID，形如 step-3。
 *
 * Args:
 *     deviceKey: 画布所属的设备，写进画布 JSON 的 device_key。
 *
 * Returns:
 *     画布编辑器需要的图规则函数集合。
 */
export function createDeviceCanvasModel(deviceKey) {
  return {
    isActionType: isDeviceActionType,
    canConnect: kit.canConnect,
    applyConnection: kit.applyConnection,
    chainOrder: (nodes, edges) => kit.chainOrder(nodes, edges, isDeviceActionType),
    insertNode(nodes, edges, type, position, data) {
      const node = {
        id: `step-${nextStepNumber(nodes)}`,
        type,
        position,
        data: data || (type === "wait" ? { waitSeconds: 10 } : {}),
      };
      return kit.insertNodeAtEnd(nodes, edges, node);
    },
    removeNode: (nodes, edges, nodeId) =>
      kit.removeNode(nodes, edges, nodeId, isDeviceActionType),
    applyDeletion: (nodes, edges, deletion) =>
      kit.applyDeletion(nodes, edges, deletion, isDeviceActionType),
    autoLayout: (nodes, edges) => kit.autoLayout(nodes, edges, isDeviceActionType),
    // 这张画布的卡片右上角显示的是步骤 ID 而不是执行序号，所以不写 data.seq
    applySeq: (nodes) => nodes,
    serialize: (nodes, edges) =>
      kit.serializeGraph({
        format: DEVICE_CANVAS_FORMAT,
        deviceField: "device_key",
        deviceId: deviceKey,
        nodes,
        edges,
        isActionType: isDeviceActionType,
      }),
    buildInitialFlow: kit.buildInitialFlow,
    graphToFlow: (graph) =>
      kit.graphToFlow(graph, {
        isActionType: isDeviceActionType,
        prepareData: (_type, data) => ({ ...data }),
      }),
  };
}

/**
 * 判断参数值算不算没填。
 */
function isEmpty(value) {
  if (value === undefined || value === null) {
    return true;
  }
  if (typeof value === "string") {
    return !value.trim();
  }
  if (Array.isArray(value)) {
    return value.length === 0;
  }
  return false;
}

/**
 * 在浏览器里做即时校验：链路完整性、动作是否仍在能力目录、必填项、引用是否靠前。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *     catalog: 设备能力目录。
 *
 * Returns:
 *     问题列表，每项含 node_id、field、message。
 */
export function localValidate(nodes, edges, catalog) {
  const issues = [];
  const referenceTarget = /\$\{([A-Za-z0-9_\-]+)\./g;
  const { order, error } = kit.chainOrder(nodes, edges, isDeviceActionType);
  if (error) {
    issues.push({ node_id: error.nodeId, field: "", message: error.message });
    return issues;
  }
  const seen = new Set();
  order.forEach((node) => {
    const data = node.data || {};
    if (node.type === "wait") {
      const seconds = Number(data.waitSeconds);
      if (!(seconds > 0) || seconds > MAX_WAIT_SECONDS) {
        issues.push({
          node_id: node.id,
          field: "waitSeconds",
          message: `等待时长需大于 0 且不超过 ${MAX_WAIT_SECONDS} 秒`,
        });
      }
    } else {
      const action = findAction(catalog, data.actionKey);
      if (!action) {
        issues.push({ node_id: node.id, field: "actionKey", message: "请选择设备能力" });
      } else if (
        isTaskNode(catalog, data) &&
        catalog?.info_available !== false &&
        isEmpty(data.params?.task_type)
      ) {
        issues.push({
          node_id: node.id,
          field: "params.task_type",
          message: "请选择任务类型",
        });
      } else {
        (action.parameter_schema?.required || []).forEach((name) => {
          if (isEmpty(data.params?.[name])) {
            issues.push({
              node_id: node.id,
              field: `params.${name}`,
              message: `请填写参数 ${name}`,
            });
          }
        });
      }
      const text = JSON.stringify(data.params || {});
      referenceTarget.lastIndex = 0;
      let match = referenceTarget.exec(text);
      while (match) {
        if (!seen.has(match[1])) {
          issues.push({
            node_id: node.id,
            field: "",
            message: `参数引用只能引用链上靠前的步骤：${match[1]} 不在其中`,
          });
        }
        match = referenceTarget.exec(text);
      }
    }
    seen.add(node.id);
  });
  return issues;
}
```

- [ ] **Step 3: 新建能力节点表单**

创建 `frontend/src/components/deviceCanvas/CapabilityNodeForm.jsx`：

```jsx
import React from "react";
import { Input, InputNumber, Switch } from "antd";
import { useCanvasActions } from "../canvasKit/canvasContext";
import SchemaFields, { Field, JsonField } from "./SchemaFields";
import {
  WAIT_SECONDS_DEFAULT,
  findAction,
  findTaskType,
  isTaskNode,
} from "./deviceCanvasNodes";
import RamanCaptureField from "./RamanCaptureField";
import { setPath } from "./valueUtils";

const FULL_WIDTH = { width: "100%" };
const MAX_WAIT_SECONDS = 86400;
const MAX_TASK_TIMEOUT_SECONDS = 604800;

/**
 * 列出可以引用的前序步骤。
 *
 * Args:
 *     previousNodes: 链上靠前的节点。
 *     catalog: 设备能力目录。
 *
 * Returns:
 *     引用选项，每项含 stepId、title 与点选后插入的文本。
 */
function buildReferences(previousNodes, catalog) {
  return (previousNodes || []).map((node) => {
    const task = isTaskNode(catalog, node.data);
    return {
      stepId: node.id,
      title: node.data?.displayName || node.id,
      insert: task ? `\${${node.id}.task_id}` : `\${${node.id}.`,
    };
  });
}

/**
 * 需要用专用表单的参数：按设备与动作匹配，键是参数路径。
 *
 * Args:
 *     data: 节点数据。
 *
 * Returns:
 *     参数路径到组件的映射。
 */
function buildOverrides(data) {
  if (data?.deviceKey === "raman_2278" && data?.actionKey === "raman.capture") {
    return { capture: RamanCaptureField };
  }
  return {};
}

/**
 * 能力节点与等待节点的配置表单。
 *
 * Args:
 *     props.type: 节点类型，capability 或 wait。
 *     props.data: 节点数据。
 *     props.disabled: 只读时为 true。
 *     props.onChange: 字段变化回调，参数是增量补丁。
 *     props.previousNodes: 链上靠前的节点，供参数引用使用。
 *
 * Returns:
 *     表单元素。
 */
export default function CapabilityNodeForm({
  type,
  data,
  disabled = false,
  onChange,
  previousNodes = [],
}) {
  const { catalog } = useCanvasActions() || {};
  const safe = data || {};
  const references = buildReferences(previousNodes, catalog);

  /**
   * 更新一个节点字段。
   *
   * Args:
   *     field: 字段名。
   *     value: 新值。
   */
  function set(field, value) {
    onChange({ [field]: value });
  }

  /**
   * 更新 params 里的一个参数。
   *
   * Args:
   *     path: 参数路径。
   *     value: 新值。
   */
  function setParam(path, value) {
    set("params", setPath(safe.params || {}, path, value));
  }

  if (type === "wait") {
    return (
      <div className="sa-canvas-form">
        <Field label="等待时长（秒）">
          <InputNumber
            size="small"
            disabled={disabled}
            min={1}
            max={MAX_WAIT_SECONDS}
            value={safe.waitSeconds ?? WAIT_SECONDS_DEFAULT}
            onChange={(value) => set("waitSeconds", value)}
            style={FULL_WIDTH}
          />
        </Field>
      </div>
    );
  }

  const task = isTaskNode(catalog, safe);
  const action = findAction(catalog, safe.actionKey);
  const taskType = task ? findTaskType(catalog, safe.params?.task_type) : null;
  const waitForDone = safe.params?.wait_until_done !== false;

  return (
    <div className="sa-canvas-form">
      <Field label="步骤名称">
        <Input
          size="small"
          disabled={disabled}
          value={safe.displayName ?? ""}
          onChange={(event) => set("displayName", event.target.value)}
        />
      </Field>
      {task ? (
        <>
          <div className="dc-group-title">任务参数</div>
          {catalog?.info_available === false ? (
            <Field label="params">
              <JsonField
                value={safe.params?.params}
                onChange={(value) => setParam("params", value)}
                disabled={disabled}
              />
            </Field>
          ) : taskType ? (
            <SchemaFields
              schema={taskType.params_schema}
              value={safe.params?.params || {}}
              onChange={(path, value) =>
                setParam(path ? `params.${path}` : "params", value)
              }
              disabled={disabled}
              references={references}
              depth={1}
            />
          ) : (
            <div className="dc-hint">这个任务的参数定义暂不可用</div>
          )}
          <div className="dc-group-title">执行方式</div>
          <Field label="创建后立即启动">
            <Switch
              size="small"
              disabled={disabled}
              checked={safe.params?.auto_start !== false}
              onChange={(value) => setParam("auto_start", value)}
            />
          </Field>
          <Field label="设备端方法">
            <Input
              size="small"
              disabled={disabled}
              value={safe.params?.method_id ?? ""}
              placeholder="可选"
              onChange={(event) => setParam("method_id", event.target.value)}
            />
          </Field>
          <Field label="备注">
            <Input
              size="small"
              disabled={disabled}
              value={safe.params?.remark ?? ""}
              onChange={(event) => setParam("remark", event.target.value)}
            />
          </Field>
          <div className="dc-group-title">等待策略</div>
          <Field label="等到任务完成">
            <Switch
              size="small"
              disabled={disabled}
              checked={waitForDone}
              onChange={(value) => setParam("wait_until_done", value)}
            />
          </Field>
          <Field label="轮询间隔（秒）">
            <InputNumber
              size="small"
              disabled={disabled || !waitForDone}
              min={1}
              value={safe.params?.poll_interval_seconds ?? 5}
              onChange={(value) => setParam("poll_interval_seconds", value)}
              style={FULL_WIDTH}
            />
          </Field>
          <Field label="最长等待（秒）">
            <InputNumber
              size="small"
              disabled={disabled || !waitForDone}
              min={1}
              max={MAX_TASK_TIMEOUT_SECONDS}
              value={safe.params?.timeout_seconds ?? 3600}
              onChange={(value) => setParam("timeout_seconds", value)}
              style={FULL_WIDTH}
            />
          </Field>
          <Field label="超时后停止任务">
            <Switch
              size="small"
              disabled={disabled || !waitForDone}
              checked={safe.params?.stop_on_timeout !== false}
              onChange={(value) => setParam("stop_on_timeout", value)}
            />
          </Field>
        </>
      ) : (
        <>
          <div className="dc-group-title">参数</div>
          <SchemaFields
            schema={action?.parameter_schema || { type: "object" }}
            value={safe.params || {}}
            onChange={setParam}
            disabled={disabled}
            references={references}
            overrides={buildOverrides(safe)}
          />
        </>
      )}
      <Field label="步骤说明">
        <Input.TextArea
          size="small"
          rows={2}
          disabled={disabled}
          value={safe.description ?? ""}
          placeholder="记录这一步的目的或注意事项"
          onChange={(event) => set("description", event.target.value)}
        />
      </Field>
    </div>
  );
}
```

- [ ] **Step 4: 新建 Raman 采集专用表单**

创建 `frontend/src/components/deviceCanvas/RamanCaptureField.jsx`：

```jsx
import React, { useState } from "react";
import { Alert, Button, Col, Input, InputNumber, Row, Segmented, Space } from "antd";
import { LoadingOutlined } from "@ant-design/icons";
import { useCanvasActions } from "../canvasKit/canvasContext";
import { executeCameraFocus } from "../../services/deviceApi";
import { JsonField } from "./SchemaFields";

const DEFAULTS = {
  explore_time: 5,
  integer: 1,
  power_type: 2,
  laser: 20,
  grating_index: 1,
  center_wave: 724.75,
};
const FOCUS_DEFAULTS = { rt: 8000, rb: 5000, s: 3 };
const CALLBACK_URL = "http://127.0.0.1:8099/raman/jy/callback";
const FIELDS = [
  ["explore_time", "曝光时间"],
  ["integer", "积分次数"],
  ["power_type", "功率类型"],
  ["laser", "激光功率"],
  ["grating_index", "光栅"],
  ["center_wave", "中心波长"],
];
const NUMBER_STYLE = { width: "100%" };

/**
 * Raman 采集任务 capture 参数的专用表单：表单与 JSON 两种输入方式，
 * 带默认采集参数与回调地址，并提供编排时试对焦的按钮。
 *
 * Args:
 *     props.value: capture 参数当前值。
 *     props.onChange: 值变化回调。
 *     props.disabled: 只读时为 true。
 *
 * Returns:
 *     表单元素。
 */
export default function RamanCaptureField({ value, onChange, disabled = false }) {
  const actions = useCanvasActions() || {};
  const deviceKey = actions.deviceKey;
  const current = value !== null && typeof value === "object" ? value : {};
  const [mode, setMode] = useState("form");
  const [focusing, setFocusing] = useState(false);
  const [focusResult, setFocusResult] = useState(null);

  /**
   * 更新一个采集参数，同时补齐默认值与回调地址。
   *
   * Args:
   *     name: 参数名。
   *     next: 新值。
   */
  function setField(name, next) {
    onChange({ ...DEFAULTS, ...current, [name]: next, callback_url: CALLBACK_URL });
  }

  /** 编排时试对焦：直接调设备的镜头对焦接口，不影响画布内容。 */
  async function handleStartFocus() {
    setFocusing(true);
    setFocusResult(null);
    try {
      const result = await executeCameraFocus(deviceKey, { ...FOCUS_DEFAULTS });
      setFocusResult(result);
    } catch (error) {
      setFocusResult({
        code: -1,
        msg: error?.response?.data?.detail || error.message || "对焦请求失败",
      });
    } finally {
      setFocusing(false);
    }
  }

  return (
    <div className="dc-nested" style={{ width: "100%" }}>
      <Segmented
        block
        size="small"
        disabled={disabled}
        value={mode}
        options={[
          { label: "表单输入", value: "form" },
          { label: "JSON 输入", value: "json" },
        ]}
        onChange={setMode}
      />
      <Space direction="vertical" size={8} style={{ width: "100%", marginTop: 8 }}>
        {mode === "form" ? (
          <Row gutter={[8, 8]}>
            {FIELDS.map(([name, label]) => (
              <Col key={name} span={12}>
                <div className="dc-hint">{label}</div>
                <InputNumber
                  size="small"
                  disabled={disabled}
                  style={NUMBER_STYLE}
                  value={current[name] ?? DEFAULTS[name]}
                  onChange={(next) => setField(name, next)}
                />
              </Col>
            ))}
            <Col span={24}>
              <div className="dc-hint">回调地址</div>
              <Input size="small" disabled value={CALLBACK_URL} />
            </Col>
          </Row>
        ) : (
          <JsonField
            rows={5}
            value={value}
            onChange={onChange}
            disabled={disabled}
            placeholder="请输入 capture 的 JSON 内容"
          />
        )}
        <Button
          size="small"
          type="primary"
          icon={focusing ? <LoadingOutlined /> : null}
          disabled={focusing || disabled || !deviceKey}
          onClick={handleStartFocus}
        >
          {focusing ? "对焦中…" : "镜头对焦"}
        </Button>
        {focusResult ? (
          <Alert
            type={focusResult.code === 0 ? "success" : "error"}
            message={focusResult.msg}
            showIcon
          />
        ) : null}
      </Space>
    </div>
  );
}
```

- [ ] **Step 5: 登记 API 设备画布的节点**

创建 `frontend/src/components/deviceCanvas/deviceCanvasRegistry.js`：

```js
import { KIND_COLORS, WAIT_SECONDS_DEFAULT, createCapabilitySummarizer } from "./deviceCanvasNodes";
import CapabilityNodeForm from "./CapabilityNodeForm";

/** API 设备画布的全部节点类型。 */
export const DEVICE_NODE_TYPES = ["start", "end", "capability", "wait"];

/**
 * 构造 API 设备画布的节点登记项。
 *
 * Args:
 *     catalog: 设备能力目录；摘要要用它查动作名与任务类型。
 *
 * Returns:
 *     节点登记项，键是节点类型。
 */
export function buildDeviceNodeMeta(catalog) {
  return {
    start: { kind: "terminal", label: "开始", color: "#0f766e", icon: "start" },
    end: { kind: "terminal", label: "结束", color: "#0f766e", icon: "end" },
    capability: {
      kind: "action",
      label: "能力",
      color: KIND_COLORS.legacy,
      icon: "capability",
      showId: true,
      summarize: createCapabilitySummarizer(catalog),
      FormComponent: CapabilityNodeForm,
    },
    wait: {
      kind: "action",
      label: "等待",
      color: KIND_COLORS.wait,
      icon: "wait",
      showId: true,
      summarize: (data) => ({
        title: "等待",
        detail: `${data?.waitSeconds ?? WAIT_SECONDS_DEFAULT} 秒`,
      }),
      FormComponent: CapabilityNodeForm,
    },
  };
}
```

- [ ] **Step 6: 新建画布页**

创建 `frontend/src/pages/DeviceCanvasPage.jsx`：

```jsx
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Alert, Button, Spin, message } from "antd";
import {
  ApartmentOutlined,
  CheckCircleOutlined,
  CompressOutlined,
  SaveOutlined,
} from "@ant-design/icons";
import CanvasEditor from "../components/canvasKit/CanvasEditor";
import CanvasNode from "../components/canvasKit/CanvasNode";
import CanvasShell from "../components/canvasKit/CanvasShell";
import NodePalette from "../components/canvasKit/NodePalette";
import SaveTemplateDialog from "../components/canvasKit/SaveTemplateDialog";
import { DEVICE_NODE_TYPES, buildDeviceNodeMeta } from "../components/deviceCanvas/deviceCanvasRegistry";
import { buildPaletteGroups } from "../components/deviceCanvas/deviceCanvasNodes";
import { createDeviceCanvasModel, localValidate } from "../components/deviceCanvas/deviceCanvasModel";
import {
  fetchDeviceCatalog,
  saveDeviceCanvasTemplate,
  validateDeviceCanvas,
} from "../services/deviceCanvasApi";
import { fetchWorkflowTemplateDetail } from "../services/workflowTemplateApi";
import "../components/canvasKit/canvas-kit.css";
import "../components/deviceCanvas/device-canvas.css";

const TEMPLATES_ROUTE = "/workflows/templates";
const PALETTE_HINT =
  "点击或拖入画布添加，新节点接到链路末尾；每个节点一进一出。点节点卡片展开参数，再点一次收起。";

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
 * API 设备画布页：选一台 API 接入设备，把它的能力拖成一条线，保存为工作流模板。
 *
 * Returns:
 *     全屏画板。
 */
export default function DeviceCanvasPage() {
  const params = useParams();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const templateIdParam = params.templateId || "new";
  const versionParam = params.version || "";
  const mode = params.mode || "view";
  const presetDeviceKey = searchParams.get("device_key") || "";
  const isCreating = templateIdParam === "new";

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [detail, setDetail] = useState(null);
  const [title, setTitle] = useState("新建工作流");
  const [deviceKey, setDeviceKey] = useState(presetDeviceKey);
  const [catalog, setCatalog] = useState(null);
  const [initialGraph, setInitialGraph] = useState(null);
  const [graph, setGraph] = useState(null);
  const [serverIssues, setServerIssues] = useState([]);
  const [serverOk, setServerOk] = useState(null);
  const [saveOpen, setSaveOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const editorRef = useRef(null);

  const editable = isCreating || mode === "edit";

  useEffect(() => {
    if (isCreating) {
      return undefined;
    }
    let cancelled = false;
    setLoading(true);
    (async () => {
      try {
        const data = await fetchWorkflowTemplateDetail(templateIdParam, versionParam);
        if (cancelled) {
          return;
        }
        setDetail(data);
        setTitle(data.name || data.template_id);
        setDeviceKey(data.device_key || "");
        setInitialGraph(
          data.layout && Array.isArray(data.layout.nodes) ? data.layout : null
        );
        setLoadError("");
      } catch (error) {
        if (!cancelled) {
          setLoadError(errorText(error, "模板加载失败"));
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
  }, [isCreating, templateIdParam, versionParam]);

  useEffect(() => {
    if (!deviceKey) {
      setCatalog(null);
      return undefined;
    }
    let cancelled = false;
    setLoading(true);
    fetchDeviceCatalog(deviceKey)
      .then((data) => {
        if (!cancelled) {
          setCatalog(data);
          setLoadError("");
        }
      })
      .catch((error) => {
        if (!cancelled) {
          setCatalog(null);
          setLoadError(errorText(error, "设备能力目录加载失败"));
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
  }, [deviceKey]);

  const model = useMemo(() => createDeviceCanvasModel(deviceKey), [deviceKey]);
  const nodeTypes = useMemo(
    () => Object.fromEntries(DEVICE_NODE_TYPES.map((type) => [type, CanvasNode])),
    []
  );
  const nodeMeta = useMemo(() => buildDeviceNodeMeta(catalog), [catalog]);
  const paletteGroups = useMemo(() => buildPaletteGroups(catalog), [catalog]);
  const contextValue = useMemo(
    () => ({
      catalog,
      deviceKey,
      getNodeMeta: (type) => nodeMeta[type],
    }),
    [catalog, deviceKey, nodeMeta]
  );

  const handleGraphChange = useCallback((next) => setGraph(next), []);

  const localIssues = useMemo(
    () => (graph && catalog ? localValidate(graph.nodes, graph.edges, catalog) : []),
    [graph, catalog]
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
   * 调服务端校验，返回是否通过。
   *
   * Returns:
   *     校验通过返回 true。
   */
  async function handleValidate() {
    if (!graph || !deviceKey) {
      return false;
    }
    try {
      const result = await validateDeviceCanvas(deviceKey, graph);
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

  /** 点「保存」：先校验，通过后才弹出保存窗口。 */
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
      const saved = await saveDeviceCanvasTemplate({
        template_id: values.template_id.trim(),
        template_version: values.template_version.trim(),
        device_key: deviceKey,
        name: values.name.trim(),
        remark: values.remark?.trim() || "",
        graph,
      });
      message.success(`已保存 ${saved.template_id}@${saved.template_version}`);
      setSaveOpen(false);
      navigate(
        `/device-canvas/${encodeURIComponent(saved.template_id)}/${encodeURIComponent(saved.template_version)}/edit`,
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

  const editorKey = `${templateIdParam}:${versionParam}:${deviceKey}`;

  const badge = detail ? (
    <span
      className="sa-canvas-header__badge"
      title={`${detail.template_id}@${detail.template_version}`}
    >
      {detail.template_id}@{detail.template_version}
    </span>
  ) : editable ? (
    <span className="sa-canvas-header__badge is-draft">未保存</span>
  ) : null;

  const validationText = structureIssue
    ? structureIssue.message
    : issues.length
      ? `${issues.length} 个配置问题，点此定位到问题节点`
      : serverOk
        ? "校验通过"
        : serverOk === false
          ? "服务端校验未通过，请重试"
          : "链路完整，点「校验」按设备能力检查";
  const validation =
    editable && catalog && graph
      ? {
          status: issues.length ? "issues" : serverOk ? "ok" : "pending",
          text: validationText,
          onClick: () => {
            const target = issues.find((issue) => issue.node_id);
            if (target) {
              editorRef.current?.focusNode(target.node_id);
            }
          },
        }
      : null;

  return (
    <CanvasShell
      onBack={() => navigate(TEMPLATES_ROUTE)}
      crumb="工作流中心 / 设备工作流画板"
      badge={badge}
      title={title}
      meta={catalog ? `设备：${catalog.name || deviceKey}` : null}
      toolbar={
        <>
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
          {editable && <Button onClick={() => navigate(TEMPLATES_ROUTE)}>取消</Button>}
          {editable && (
            <Button type="primary" icon={<SaveOutlined />} onClick={handleSaveClick}>
              保存
            </Button>
          )}
        </>
      }
      alert={
        catalog && catalog.info_available === false ? (
          <Alert
            type="warning"
            showIcon
            className="dc-canvas-alert"
            message="设备信息暂不可用，节点库按基本能力显示，任务类型与参数需要手填。"
          />
        ) : null
      }
      palette={
        editable && catalog ? (
          <NodePalette
            groups={paletteGroups}
            hint={PALETTE_HINT}
            onAdd={(item) => editorRef.current?.addNode(item.type, undefined, item.data)}
            onDragStart={(event, item) => {
              event.dataTransfer.setData(
                "application/speclabos-canvas-node",
                JSON.stringify({ type: item.type, data: item.data })
              );
              event.dataTransfer.effectAllowed = "move";
            }}
          />
        ) : null
      }
      validation={validation}
    >
      {loading ? (
        <div className="sa-canvas-center">
          <Spin />
        </div>
      ) : loadError ? (
        <Alert type="error" showIcon message={loadError} />
      ) : catalog ? (
        <CanvasEditor
          key={editorKey}
          ref={editorRef}
          nodeTypes={nodeTypes}
          nodeMeta={nodeMeta}
          model={model}
          initialGraph={initialGraph}
          readOnly={!editable}
          contextValue={contextValue}
          issues={issues}
          onChange={handleGraphChange}
        />
      ) : null}
      <SaveTemplateDialog
        open={saveOpen}
        isNew={isCreating}
        template={detail}
        saving={saving}
        onCancel={() => setSaveOpen(false)}
        onOk={handleSave}
      />
    </CanvasShell>
  );
}
```

画布页自己不带选设备窗口：新建时设备由模板页的选设备窗口选好，通过 `device_key` 传进来。在组件的 `const editable = isCreating || mode === "edit";` 的下一行加：

```jsx

  // 没带设备直接打开新建地址时，回到模板页去选设备
  useEffect(() => {
    if (isCreating && !presetDeviceKey) {
      navigate(TEMPLATES_ROUTE, { replace: true });
    }
  }, [isCreating, presetDeviceKey, navigate]);
```

- [ ] **Step 7: 加路由**

Task 18 会把 `router.jsx` 整个重写并带上这条路由；这里先加一次，是为了让画布页在 Task 18 之前就能打开。打开 `frontend/src/router.jsx`，在 `const SmartAccessCanvasPage = lazy(() => import("./pages/SmartAccessCanvasPage"));` 的下一行加：

```jsx
const DeviceCanvasPage = lazy(() => import("./pages/DeviceCanvasPage"));
```

在文件末尾 `export const router = createBrowserRouter([` 的数组里，`/smartaccess-canvas/:templateId/:version?/:mode?` 那一项的后面加：

```jsx
  {
    path: "/device-canvas/:templateId/:version?/:mode?",
    element: (
      <RequireAuth>{withSuspense(<DeviceCanvasPage />)}</RequireAuth>
    ),
  },
```

- [ ] **Step 8: 构建检查**

Run: `cd E:/github_project/SpecLabOS/frontend && npm run build`
Expected: 最后一行是 `✓ built in …`，没有 `error`。

- [ ] **Step 9: 提交**

```bash
cd E:/github_project/SpecLabOS && git add frontend/src/components/deviceCanvas frontend/src/pages/DeviceCanvasPage.jsx frontend/src/router.jsx
git commit -m "新增 API 设备画布" -m "- 节点库按设备能力目录生成：历史设备一组设备能力，标准设备分任务、控制、查询三组
- 任务节点按任务类型的参数定义生成表单，可配等待策略；参数可引用前序步骤的结果
- 步骤编号即步骤 ID，插入节点不重排；Raman 采集的专用表单与试对焦保留"
```

---
### Task 16: 统一的工作流模板列表页

**Files:**
- Create: `frontend/src/pages/WorkflowTemplatesPage.jsx`

**Interfaces:**
- Consumes: Task 14 的 `fetchWorkflowTemplates`、`fetchWorkflowTemplateDetail`、`deleteWorkflowTemplate`、`createWorkflowRun`；Task 13 的 `DevicePicker`；现有的 `createSmartAccessRun`、`deleteSmartAccessTemplate`、`fetchSmartAccessTemplateDetail`。
- Produces: 默认导出的 `WorkflowTemplatesPage`，路由 `/workflows/templates`（Task 18 挂上）。

- [ ] **Step 1: 新建页面**

创建 `frontend/src/pages/WorkflowTemplatesPage.jsx`：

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

import DevicePicker from "../components/canvasKit/DevicePicker";
import PageToolbar from "../components/PageToolbar";
import StatusTag from "../components/StatusTag";
import { fetchDevices } from "../services/deviceApi";
import {
  createSmartAccessRun,
  deleteSmartAccessTemplate,
  fetchSmartAccessTemplateDetail,
} from "../services/smartaccessApi";
import { createWorkflowRun } from "../services/workflowApi";
import {
  deleteWorkflowTemplate,
  fetchWorkflowTemplateDetail,
  fetchWorkflowTemplates,
} from "../services/workflowTemplateApi";

const { Text } = Typography;

const EMPTY_FILTERS = { keyword: "", access_type: "all", source: "all" };

const ACCESS_TYPE_OPTIONS = [
  { label: "全部接入方式", value: "all" },
  { label: "API 接入", value: "api" },
  { label: "SmartAccess 接入", value: "smartaccess" },
];

const SOURCE_OPTIONS = [
  { label: "全部来源", value: "all" },
  { label: "云端创建", value: "web" },
  { label: "站端发布", value: "smartaccess" },
];

const SOURCE_LABELS = { web: "云端创建", smartaccess: "站端发布" };
const ACCESS_LABELS = { api: "API 接入", smartaccess: "SmartAccess 接入" };
const INPUT_PLACEHOLDER = "{input}";

/**
 * 判断文本或列表中是否包含运行时输入占位符。
 *
 * Args:
 *     value: 待检查的文本或文本列表。
 *
 * Returns:
 *     包含 {input} 占位符时返回 true。
 */
function containsInputPlaceholder(value) {
  if (typeof value === "string") {
    return value.includes(INPUT_PLACEHOLDER);
  }
  if (Array.isArray(value)) {
    return value.some((item) => containsInputPlaceholder(item));
  }
  return false;
}

/**
 * 提取 SmartAccess 工作流里需要用户填写的运行时输入。
 *
 * Args:
 *     workflow: SmartAccess 工作流定义。
 *
 * Returns:
 *     运行时输入字段列表，每项含 key 与 label。
 */
function getSmartAccessRuntimeFields(workflow) {
  const steps = Array.isArray(workflow?.steps) ? workflow.steps : [];
  return steps.flatMap((step) => {
    const isTypeInput =
      step?.action === "type" &&
      step?.input_mode === "free" &&
      containsInputPlaceholder(step?.value);
    const isOcrInput =
      step?.action === "ocr" &&
      containsInputPlaceholder([step?.expected_text, step?.expected_candidates || []]);
    if (!isTypeInput && !isOcrInput) {
      return [];
    }
    return [
      {
        key: String(step?.id || ""),
        label: [
          step?.id || "未命名步骤",
          step?.action === "type" ? "输入" : "OCR识别",
          step?.anchor_id,
        ]
          .filter(Boolean)
          .join(" / "),
      },
    ];
  });
}

/**
 * 把 API 模板的运行时输入键拆成给人看的标签。
 *
 * Args:
 *     key: 形如 step-1.params.params.sample_name 的键。
 *
 * Returns:
 *     形如「step-1 · params.sample_name」的标签。
 */
function describeRuntimeKey(key) {
  const [stepId, ...rest] = String(key).split(".");
  const path = rest.join(".").replace(/^params\./, "");
  return path ? `${stepId} · ${path}` : stepId;
}

/**
 * 把对象格式化为可读 JSON 文本。
 *
 * Args:
 *     value: 需要展示的数据。
 *
 * Returns:
 *     格式化后的文本。
 */
function formatJson(value) {
  try {
    return JSON.stringify(value || {}, null, 2);
  } catch (error) {
    return "{}";
  }
}

/**
 * 提取接口错误中的可读提示。
 *
 * Args:
 *     error: axios 请求异常对象。
 *     fallback: 后端未返回可读信息时的兜底提示。
 *
 * Returns:
 *     可读的错误文本。
 */
function getRequestErrorMessage(error, fallback) {
  const detail = error?.response?.data?.detail;
  if (typeof detail === "string" && detail.trim()) {
    if (detail.startsWith("无设备控制权限")) {
      return "无设备控制权限，请联系管理员申请";
    }
    return detail;
  }
  if (Array.isArray(detail) && detail.length > 0) {
    return (
      detail.map((item) => item?.msg || item?.message || "").filter(Boolean).join("；") ||
      fallback
    );
  }
  const messageText = error?.response?.data?.message;
  if (typeof messageText === "string" && messageText.trim()) {
    return messageText;
  }
  if (detail && typeof detail.message === "string" && detail.message.trim()) {
    return detail.message;
  }
  return fallback;
}

/**
 * 工作流模板页：API 接入与 SmartAccess 接入的模板放在同一个列表里。
 *
 * Returns:
 *     模板列表、下发抽屉与新建入口。
 */
export default function WorkflowTemplatesPage() {
  const navigate = useNavigate();
  const [filterForm] = Form.useForm();
  const [runForm] = Form.useForm();
  const [runtimeInputForm] = Form.useForm();
  const [templates, setTemplates] = useState([]);
  const [deviceNames, setDeviceNames] = useState({});
  const [detail, setDetail] = useState(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [runtimeInputModalOpen, setRuntimeInputModalOpen] = useState(false);
  const [runtimeFields, setRuntimeFields] = useState([]);
  const [pendingRunValues, setPendingRunValues] = useState(null);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [loading, setLoading] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);

  /**
   * 加载模板列表。
   *
   * Args:
   *     filters: 当前筛选条件。
   */
  async function loadTemplates(filters = filterForm.getFieldsValue()) {
    setLoading(true);
    try {
      const items = await fetchWorkflowTemplates(filters);
      setTemplates(items);
      setLoadFailed(false);
    } catch (error) {
      setTemplates([]);
      setLoadFailed(true);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    filterForm.setFieldsValue(EMPTY_FILTERS);
    loadTemplates(EMPTY_FILTERS);
  }, []);

  useEffect(() => {
    let cancelled = false;
    fetchDevices()
      .then((items) => {
        if (cancelled) {
          return;
        }
        setDeviceNames(Object.fromEntries(items.map((item) => [item.key, item.name])));
      })
      .catch(() => {
        if (!cancelled) {
          setDeviceNames({});
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  /**
   * 模板目标设备的显示名，查不到名称时显示设备标识。
   *
   * Args:
   *     record: 模板列表项。
   *
   Returns:
   *     设备名称。
   */
  function deviceName(record) {
    const key = record.device_key || record.anchor_profile || "";
    if (!key) {
      return "--";
    }
    const lookupKey =
      record.access_type === "api" ? key : `smartaccess:${key}`;
    return deviceNames[lookupKey] || key;
  }

  const columns = [
    { title: "模板 ID", dataIndex: "template_id", key: "template_id" },
    { title: "版本", dataIndex: "template_version", key: "template_version" },
    { title: "名称", dataIndex: "name", key: "name" },
    {
      title: "接入方式",
      dataIndex: "access_type",
      key: "access_type",
      render: (value) => (
        <Tag color={value === "api" ? "geekblue" : "blue"}>{ACCESS_LABELS[value] || value}</Tag>
      ),
    },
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
    {
      title: "目标设备",
      dataIndex: "device_key",
      key: "device_key",
      render: (value, record) => (
        <span title={value || ""}>{deviceName(record)}</span>
      ),
    },
    { title: "步骤数", dataIndex: "step_count", key: "step_count" },
    { title: "发布人", dataIndex: "published_by", key: "published_by" },
    { title: "发布时间", dataIndex: "published_at", key: "published_at" },
    {
      title: "操作",
      key: "actions",
      render: (_, record) => {
        const isApi = record.access_type === "api";
        const base = isApi
          ? `/device-canvas/${encodeURIComponent(record.template_id)}/${encodeURIComponent(record.template_version)}`
          : `/smartaccess-canvas/${encodeURIComponent(record.template_id)}/${encodeURIComponent(record.template_version)}`;
        const query = `?source_device_id=${encodeURIComponent(record.source_device_id || "")}`;
        return (
          <Space size={0}>
            {isApi || record.source === "web" ? (
              <Button
                type="link"
                size="small"
                icon={<EditOutlined />}
                onClick={(e) => {
                  e.stopPropagation();
                  navigate(isApi ? `${base}/edit` : `${base}/edit${query}`);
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
                openDispatch(record);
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
  ];

  /**
   * 打开发下发抽屉并加载模板详情。
   *
   * Args:
   *     record: 模板列表项。
   */
  async function openDispatch(record) {
    setDrawerOpen(true);
    setDetailLoading(true);
    setDetail(record);
    try {
      const data =
        record.access_type === "api"
          ? await fetchWorkflowTemplateDetail(record.template_id, record.template_version)
          : await fetchSmartAccessTemplateDetail(
              record.template_id,
              record.template_version,
              record.source_device_id
            );
      setDetail(data);
      if (record.access_type === "api") {
        setRuntimeFields(
          (data.runtime_input_keys || []).map((key) => ({ key, label: describeRuntimeKey(key) }))
        );
      } else {
        setRuntimeFields([]);
        runForm.setFieldsValue({
          smartaccess_node_id: data.source_device_id || "",
          target_device_id: data.anchor_profile || "",
        });
      }
    } catch (error) {
      message.error("模板详情加载失败");
    } finally {
      setDetailLoading(false);
    }
  }

  /**
   * 发起运行。
   *
   * Args:
   *     values: SmartAccess 的运行表单值，API 模板不用。
   *     runtimeInputs: 运行时输入，键是运行时输入的键或 SmartAccess 的步骤 ID。
   *
   * Returns:
   *     发起成功返回 true。
   */
  async function submitRun(values, runtimeInputs = {}) {
    if (!detail?.template_id || !detail?.template_version) {
      return false;
    }
    setSubmitting(true);
    try {
      if (detail.access_type === "api") {
        await createWorkflowRun({
          template_id: detail.template_id,
          template_version: detail.template_version,
          runtime_inputs: runtimeInputs,
        });
        message.success("任务已发起");
      } else {
        await createSmartAccessRun({
          template_id: detail.template_id,
          template_version: detail.template_version,
          smartaccess_node_id:
            values?.smartaccess_node_id || detail.source_device_id || "",
          target_device_id: values?.target_device_id || detail.anchor_profile || "",
          runtime_inputs: runtimeInputs,
          requested_by: "web",
        });
        message.success("SmartAccess 任务已发起");
      }
      setDrawerOpen(false);
      return true;
    } catch (error) {
      message.error(`任务发起失败：${getRequestErrorMessage(error, "请稍后重试")}`);
      return false;
    } finally {
      setSubmitting(false);
    }
  }

  /**
   * 点「发起运行」：有运行时输入先弹窗填写，没有就直接发起。
   *
   * Args:
   *     values: SmartAccess 的运行表单值；API 模板没有表单，不传。
   */
  async function handleRunSubmit(values) {
    const fields =
      detail?.access_type === "api"
        ? runtimeFields
        : getSmartAccessRuntimeFields(detail?.workflow);
    if (fields.length === 0) {
      await submitRun(values);
      return;
    }
    runtimeInputForm.resetFields();
    setRuntimeFields(fields);
    setPendingRunValues(values || null);
    setRuntimeInputModalOpen(true);
  }

  /** 填完运行时输入后发起运行。 */
  async function submitRuntimeInputs() {
    const values = await runtimeInputForm.validateFields();
    const started = await submitRun(
      pendingRunValues || runForm.getFieldsValue(),
      values.runtime_inputs || {}
    );
    if (started) {
      setRuntimeInputModalOpen(false);
      setPendingRunValues(null);
    }
  }

  /**
   * 删除模板。
   *
   * Args:
   *     record: 模板记录。
   */
  function handleDelete(record) {
    Modal.confirm({
      title: "确认删除",
      content: `确定要删除模板 ${record.template_id}@${record.template_version} 吗？`,
      okText: "确认删除",
      okType: "danger",
      cancelText: "取消",
      onOk: async () => {
        try {
          if (record.access_type === "api") {
            await deleteWorkflowTemplate(record.template_id, record.template_version);
          } else {
            await deleteSmartAccessTemplate(
              record.template_id,
              record.template_version,
              record.source_device_id
            );
          }
          message.success("模板已删除");
          loadTemplates();
        } catch {
          message.error("模板删除失败");
        }
      },
    });
  }

  /**
   * 选定设备后进入对应的画布。
   *
   * Args:
   *     candidate: 选中的设备。
   */
  function handleDeviceChosen(candidate) {
    setPickerOpen(false);
    if (candidate.kind === "api") {
      navigate(`/device-canvas/new?device_key=${encodeURIComponent(candidate.key)}`);
      return;
    }
    navigate(`/smartaccess-canvas/new?device_id=${encodeURIComponent(candidate.device_id)}`);
  }

  const isApiDetail = detail?.access_type === "api";

  return (
    <section className="page-section">
      <PageToolbar />
      <div style={{ marginBottom: 16 }}>
        <Text type="secondary">
          工作流模板：API 接入与 SmartAccess 接入的模板都在这里，云端创建的可进画布编辑。
        </Text>
      </div>
      <Card
        title="工作流模板"
        extra={
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <Button type="primary" icon={<PlusOutlined />} onClick={() => setPickerOpen(true)}>
              新建工作流
            </Button>
            <Form form={filterForm} layout="inline" onFinish={loadTemplates}>
              <Form.Item name="keyword" style={{ marginBottom: 0 }}>
                <Input allowClear placeholder="搜索模板 ID 或名称" style={{ width: 200 }} />
              </Form.Item>
              <Form.Item name="access_type" style={{ marginBottom: 0 }}>
                <Select options={ACCESS_TYPE_OPTIONS} style={{ width: 150 }} />
              </Form.Item>
              <Form.Item name="source" style={{ marginBottom: 0 }}>
                <Select options={SOURCE_OPTIONS} style={{ width: 130 }} />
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
                      filterForm.setFieldsValue(EMPTY_FILTERS);
                      loadTemplates(EMPTY_FILTERS);
                    }}
                  >
                    重置
                  </Button>
                </Space>
              </Form.Item>
            </Form>
          </div>
        }
      >
        <Table
          rowKey={(record) =>
            `${record.access_type}:${record.template_id}:${record.template_version}:${record.source_device_id || ""}`
          }
          columns={columns}
          dataSource={templates}
          loading={loading}
          pagination={{ pageSize: 8, showSizeChanger: false }}
          locale={{
            emptyText: loadFailed ? (
              <Empty description="模板接口暂不可用" />
            ) : (
              <Empty description="暂无工作流模板" />
            ),
          }}
          onRow={(record) => ({
            onClick: () => openDispatch(record),
            style: { cursor: "pointer" },
          })}
        />
      </Card>
      <Drawer
        title={detail ? `${detail.template_id}@${detail.template_version}` : "模板详情"}
        width={720}
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        destroyOnClose
      >
        <Space direction="vertical" size={16} style={{ width: "100%" }}>
          <Descriptions column={1} size="small" bordered>
            <Descriptions.Item label="名称">{detail?.name || "--"}</Descriptions.Item>
            <Descriptions.Item label="模板状态">
              <StatusTag status={detail?.status} />
            </Descriptions.Item>
            <Descriptions.Item label="接入方式">
              {ACCESS_LABELS[detail?.access_type] || "--"}
            </Descriptions.Item>
            <Descriptions.Item label="目标设备">
              {detail ? deviceName(detail) : "--"}
            </Descriptions.Item>
            {isApiDetail ? null : (
              <Descriptions.Item label="发布执行端">
                {detail?.source_device_id || "--"}
              </Descriptions.Item>
            )}
            <Descriptions.Item label="来源">
              {SOURCE_LABELS[detail?.source] || "站端发布"}
              {detail?.stale ? (
                <Tag color="orange" style={{ marginLeft: 8 }}>
                  设备能力或锚点已更新，请复核
                </Tag>
              ) : null}
            </Descriptions.Item>
            <Descriptions.Item label="备注">{detail?.remark || "--"}</Descriptions.Item>
            <Descriptions.Item label="发布人">{detail?.published_by || "--"}</Descriptions.Item>
            <Descriptions.Item label="步骤数">
              {detail?.step_count ?? detail?.workflow?.steps?.length ?? "--"}
            </Descriptions.Item>
            <Descriptions.Item label="发布时间">{detail?.published_at || "--"}</Descriptions.Item>
          </Descriptions>
          {isApiDetail ? (
            <>
              <Button
                type="primary"
                icon={<PlayCircleOutlined />}
                loading={submitting}
                disabled={detailLoading}
                onClick={() => handleRunSubmit()}
              >
                发起运行
              </Button>
              <Card size="small" title="工作流步骤">
                <ol style={{ margin: 0, paddingLeft: 20 }}>
                  {(detail?.workflow?.steps || []).map((step) => (
                    <li key={step.step_id}>
                      {step.display_name || step.step_id}
                      <Text type="secondary" style={{ marginLeft: 8 }}>
                        {step.action_key}
                      </Text>
                    </li>
                  ))}
                </ol>
              </Card>
            </>
          ) : (
            <>
              <Form form={runForm} layout="vertical" onFinish={handleRunSubmit}>
                <Form.Item
                  label="SmartAccess 执行端电脑"
                  name="smartaccess_node_id"
                  rules={[{ required: true, message: "请输入 SmartAccess 执行端电脑 ID" }]}
                >
                  <Input placeholder="例如 lab-pc-01" />
                </Form.Item>
                <Form.Item
                  label="目标设备/软件"
                  name="target_device_id"
                  rules={[{ required: true, message: "请输入目标设备或软件标识" }]}
                >
                  <Input placeholder="例如 vpn软件、weixin" />
                </Form.Item>
                <Button
                  type="primary"
                  htmlType="submit"
                  icon={<PlayCircleOutlined />}
                  loading={submitting}
                  disabled={detailLoading}
                >
                  发起运行
                </Button>
              </Form>
              <Card size="small" title="模板工作流">
                <pre
                  style={{
                    margin: 0,
                    padding: 16,
                    borderRadius: 8,
                    background: "#f7f8fc",
                    overflowX: "auto",
                    whiteSpace: "pre-wrap",
                    wordBreak: "break-word",
                    fontSize: 13,
                    lineHeight: 1.6,
                  }}
                >
                  {formatJson(detail?.workflow)}
                </pre>
              </Card>
            </>
          )}
        </Space>
      </Drawer>
      <Modal
        title="填写运行时输入"
        open={runtimeInputModalOpen}
        okText="确认发起"
        cancelText="取消"
        confirmLoading={submitting}
        onOk={submitRuntimeInputs}
        onCancel={() => setRuntimeInputModalOpen(false)}
        destroyOnClose
      >
        <Text type="secondary">请填写工作流本次运行所需的输入内容。</Text>
        <Form form={runtimeInputForm} layout="vertical" style={{ marginTop: 16 }}>
          {runtimeFields.map((field) => (
            <Form.Item
              key={field.key}
              label={field.label}
              name={["runtime_inputs", field.key]}
              rules={[{ required: true, message: "请输入内容" }]}
            >
              <Input placeholder="请输入内容" allowClear />
            </Form.Item>
          ))}
        </Form>
      </Modal>
      <DevicePicker
        open={pickerOpen}
        onCancel={() => setPickerOpen(false)}
        onConfirm={handleDeviceChosen}
      />
    </section>
  );
}
```

- [ ] **Step 2: 构建检查**

Run: `cd E:/github_project/SpecLabOS/frontend && npm run build`
Expected: 最后一行是 `✓ built in …`，没有 `error`。这个页面此时还没有挂路由，不影响构建。

- [ ] **Step 3: 提交**

```bash
cd E:/github_project/SpecLabOS && git add frontend/src/pages/WorkflowTemplatesPage.jsx
git commit -m "新增统一的工作流模板列表页" -m "- API 接入与 SmartAccess 接入的模板并排展示，可按接入方式与来源筛选
- 新建时先选设备，两种接入方式进入各自的画布
- 下发抽屉按接入方式区分，运行时输入统一下发时填写"
```

---

### Task 17: 统一的任务运行列表与运行详情

**Files:**
- Modify: `frontend/src/pages/WorkflowRunsPage.jsx`（整个文件重写）
- Modify: `frontend/src/pages/WorkflowRunDetailPage.jsx`（整个文件重写）

**Interfaces:**
- Consumes: Task 14 的 `bindRunDataFile`、`unbindRunDataFile`；现有的 `fetchWorkflowRuns`、`fetchWorkflowRunDetail`。
- Produces: 两个页面的默认导出不变，Task 18 把它们挂到 `/tasks/runs` 和 `/runs/:runId`。

- [ ] **Step 1: 重写任务运行列表页**

把 `frontend/src/pages/WorkflowRunsPage.jsx` 整个文件替换成：

```jsx
import React, { useEffect, useState } from "react";
import { Button, Card, Empty, Form, Input, Select, Space, Table, Tag, Typography } from "antd";
import { ReloadOutlined } from "@ant-design/icons";
import { useNavigate } from "react-router-dom";

import PageToolbar from "../components/PageToolbar";
import StatusTag from "../components/StatusTag";
import { fetchWorkflowRuns } from "../services/workflowApi";

const { Text } = Typography;

const EMPTY_FILTERS = { keyword: "", status: "all", source: "all" };

const STATUS_OPTIONS = [
  { label: "全部状态", value: "all" },
  { label: "等待中", value: "pending" },
  { label: "排队中", value: "queued" },
  { label: "已接收", value: "accepted" },
  { label: "运行中", value: "running" },
  { label: "已完成", value: "success" },
  { label: "失败", value: "failed" },
  { label: "阻塞", value: "blocked" },
  { label: "已拒绝", value: "rejected" },
  { label: "已取消", value: "cancelled" },
];

const SOURCE_OPTIONS = [
  { label: "全部接入方式", value: "all" },
  { label: "API 接入", value: "speclabos" },
  { label: "SmartAccess 接入", value: "smartaccess" },
];

const SOURCE_LABELS = { speclabos: "API 接入", smartaccess: "SmartAccess 接入" };

const columns = [
  { title: "任务编号", dataIndex: "run_id", key: "run_id" },
  { title: "工作流名称", dataIndex: "workflow_name", key: "workflow_name" },
  {
    title: "接入方式",
    dataIndex: "source",
    key: "source",
    render: (value) => (
      <Tag color={value === "speclabos" ? "geekblue" : "blue"}>
        {SOURCE_LABELS[value] || value}
      </Tag>
    ),
  },
  {
    title: "目标设备",
    dataIndex: "device_key",
    key: "device_key",
    render: (value) => value || "--",
  },
  {
    title: "执行端",
    dataIndex: "smartaccess_node_id",
    key: "smartaccess_node_id",
    render: (value) => value || "--",
  },
  {
    title: "状态",
    dataIndex: "status",
    key: "status",
    render: (value) => <StatusTag status={value} />,
  },
  {
    title: "进度",
    dataIndex: "current_step_index",
    key: "current_step_index",
    render: (value, record) => `${value}/${record.total_steps || value}`,
  },
  {
    title: "模板",
    dataIndex: "template_id",
    key: "template_id",
    render: (value, record) =>
      value ? `${value}@${record.template_version || ""}` : "--",
  },
  { title: "启动时间", dataIndex: "started_at", key: "started_at" },
];

/**
 * 任务运行页：API 接入与 SmartAccess 接入的任务放在同一个列表里。
 *
 * Returns:
 *     任务运行列表与筛选栏。
 */
export default function WorkflowRunsPage() {
  const navigate = useNavigate();
  const [form] = Form.useForm();
  const [runs, setRuns] = useState([]);
  const [loading, setLoading] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);

  /**
   * 加载运行记录列表。
   *
   * Args:
   *     filters: 当前筛选条件。
   */
  async function loadRuns(filters = form.getFieldsValue()) {
    setLoading(true);
    try {
      const items = await fetchWorkflowRuns(filters);
      setRuns(items);
      setLoadFailed(false);
    } catch (error) {
      setRuns([]);
      setLoadFailed(true);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    form.setFieldsValue(EMPTY_FILTERS);
    loadRuns(EMPTY_FILTERS);
  }, []);

  return (
    <section className="page-section">
      <PageToolbar />
      <Text type="secondary" style={{ display: "block", marginBottom: 16 }}>
        查看由工作流模板发起的任务记录，API 接入与 SmartAccess 接入都在这里。
      </Text>
      <Card
        title="任务运行"
        extra={
          <Form form={form} layout="inline" onFinish={loadRuns}>
            <Form.Item name="keyword" style={{ marginBottom: 0 }}>
              <Input allowClear placeholder="搜索任务编号或工作流名称" style={{ width: 220 }} />
            </Form.Item>
            <Form.Item name="status" style={{ marginBottom: 0 }}>
              <Select options={STATUS_OPTIONS} style={{ width: 140 }} />
            </Form.Item>
            <Form.Item name="source" style={{ marginBottom: 0 }}>
              <Select options={SOURCE_OPTIONS} style={{ width: 170 }} />
            </Form.Item>
            <Form.Item style={{ marginBottom: 0 }}>
              <Space>
                <Button htmlType="submit" type="primary">
                  查询
                </Button>
                <Button
                  icon={<ReloadOutlined />}
                  onClick={() => {
                    form.resetFields();
                    form.setFieldsValue(EMPTY_FILTERS);
                    loadRuns(EMPTY_FILTERS);
                  }}
                >
                  重置
                </Button>
              </Space>
            </Form.Item>
          </Form>
        }
      >
        <Table
          rowKey="run_id"
          columns={columns}
          dataSource={runs}
          loading={loading}
          pagination={{ pageSize: 8, showSizeChanger: false }}
          locale={{
            emptyText: loadFailed ? (
              <Empty description="任务接口暂不可用" />
            ) : (
              <Empty description="暂无任务记录" />
            ),
          }}
          onRow={(record) => ({
            onClick: () => navigate(`/runs/${record.run_id}`),
            style: { cursor: "pointer" },
          })}
        />
      </Card>
    </section>
  );
}
```

- [ ] **Step 2: 重写运行详情页**

把 `frontend/src/pages/WorkflowRunDetailPage.jsx` 整个文件替换成：

```jsx
import React, { useEffect, useState } from "react";
import {
  Button,
  Card,
  Col,
  Descriptions,
  Drawer,
  Empty,
  List,
  message,
  Modal,
  Row,
  Space,
  Table,
  Tag,
  Tooltip,
  Typography,
} from "antd";
import {
  ArrowLeftOutlined,
  DisconnectOutlined,
  LinkOutlined,
  ProfileOutlined,
  ReloadOutlined,
} from "@ant-design/icons";
import { useNavigate, useParams } from "react-router-dom";

import PageToolbar from "../components/PageToolbar";
import RunStepTimeline from "../components/RunStepTimeline";
import StatusTag from "../components/StatusTag";
import { formatDateTime } from "../utils/datetime";
import {
  bindRunDataFile,
  fetchWorkflowRunDetail,
  unbindRunDataFile,
} from "../services/workflowApi";

const { Text } = Typography;

const SOURCE_LABELS = { speclabos: "API 接入", smartaccess: "SmartAccess 接入" };
const TRIGGER_LABELS = {
  manual: "手动发起",
  smartaccess: "SmartAccess",
  template: "模板下发",
  api: "接口调用",
  experiment_plan: "实验计划",
};

/** 事件类型到中文标签的映射，SmartAccess 事件与平台运行事件都在里面。 */
const EVENT_LABELS = {
  "run.accepted": "任务已接受",
  "run.rejected": "任务被拒绝",
  "run.started": "运行开始",
  "run.blocked": "运行阻塞",
  "run.recovered": "运行恢复",
  "run.completed": "运行完成",
  "run.failed": "运行失败",
  "run.cancelled": "运行取消",
  "step.started": "步骤开始",
  "step.updated": "步骤观察",
  "step.completed": "步骤完成",
  queued: "排队中",
  accepted: "已接受",
  running: "运行开始",
  step_started: "步骤开始",
  step_completed: "步骤完成",
  step_failed: "步骤失败",
  finished: "运行完成",
  failed: "运行失败",
  cancelled: "运行取消",
};

/**
 * 格式化文件大小展示文本。
 *
 * Args:
 *     size: 文件字节数。
 *
 * Returns:
 *     可读的大小文本。
 */
function formatFileSize(size) {
  const value = Number(size) || 0;
  if (value >= 1024 * 1024) {
    return `${(value / 1024 / 1024).toFixed(1)} MB`;
  }
  if (value >= 1024) {
    return `${(value / 1024).toFixed(1)} KB`;
  }
  return `${value} B`;
}

/**
 * 构建数据文件表格列。
 *
 * Args:
 *     onBind: 建议关联条目的确认绑定回调；为空时不渲染操作列。
 *     onUnbind: 已绑定条目的取消关联回调；为空时不渲染操作列。
 *
 * Returns:
 *     antd Table 的列配置数组。
 */
function buildDataFileColumns(onBind, onUnbind) {
  const columns = [
    {
      title: "文件名",
      dataIndex: "filename",
      key: "filename",
      ellipsis: true,
      render: (value, record) => (
        <Tooltip title={record.relative_path || value || ""}>
          {value || "--"}
        </Tooltip>
      ),
    },
    {
      title: "类型",
      dataIndex: "data_type",
      key: "data_type",
      width: 100,
      ellipsis: true,
      render: (value) => value || "--",
    },
    {
      title: "大小",
      dataIndex: "file_size",
      key: "file_size",
      width: 90,
      render: (value) => formatFileSize(value),
    },
    {
      title: "入库时间",
      dataIndex: "ingested_at",
      key: "ingested_at",
      width: 170,
      render: (value) => formatDateTime(value),
    },
  ];
  if (onBind) {
    columns.push({
      title: "操作",
      key: "actions",
      width: 100,
      render: (_, record) => (
        <Button
          type="link"
          size="small"
          icon={<LinkOutlined />}
          onClick={() => onBind(record)}
        >
          关联
        </Button>
      ),
    });
  }
  if (onUnbind) {
    columns.push({
      title: "操作",
      key: "actions",
      width: 100,
      render: (_, record) => (
        <Button
          type="link"
          size="small"
          danger
          icon={<DisconnectOutlined />}
          onClick={() => onUnbind(record)}
        >
          取消关联
        </Button>
      ),
    });
  }
  return columns;
}

/**
 * 解析事件中文标签。
 *
 * Args:
 *     event: 运行事件。
 *
 * Returns:
 *     事件中文标签，未识别时回退到事件类型原文。
 */
function formatEventLabel(event) {
  const eventType = event?.event_type || event?.type || "";
  return EVENT_LABELS[eventType] || eventType || "未命名事件";
}

/**
 * 根据事件 step_index 在步骤列表中查找步骤名。
 *
 * Args:
 *     event: 运行事件。
 *     steps: 步骤详情列表。
 *
 * Returns:
 *     匹配到的步骤名；无法匹配时返回空串。
 */
function resolveStepName(event, steps) {
  const stepIndex = event?.step_index;
  if (stepIndex === undefined || stepIndex === null || !Array.isArray(steps)) {
    return "";
  }
  const step = steps[Number(stepIndex)];
  return step?.name || "";
}

/**
 * 提取事件发生的本地时间文本。
 *
 * Args:
 *     event: 运行事件。
 *
 * Returns:
 *     时间文本，无法识别时返回 "--"。
 */
function formatEventTime(event) {
  const raw = event?.timestamp || event?.created_at || event?.time || "";
  if (!raw) return "--";
  try {
    const date = new Date(raw);
    if (Number.isNaN(date.getTime())) return raw;
    return date.toLocaleString("zh-CN", { hour12: false });
  } catch {
    return raw;
  }
}

/**
 * 将事件数据格式化为 JSON 文本。
 *
 * Args:
 *     value: 事件数据。
 *
 * Returns:
 *     格式化后的展示文本。
 */
function formatEventJson(value) {
  if (value === undefined || value === null) {
    return "暂无事件数据";
  }
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

/**
 * 提取事件附加摘要：OCR 观察、错误信息或 detail 文本。
 *
 * Args:
 *     event: 运行事件。
 *
 * Returns:
 *     附加摘要文本，没有内容时为空串。
 */
function formatEventDetail(event) {
  const payload = event?.payload || {};
  const trace = payload?.trace || {};
  const eventType = event?.event_type || "";
  if (
    eventType === "step.updated" &&
    (trace.expected_text !== undefined || trace.actual_text !== undefined)
  ) {
    const rule = `${trace.match_mode || "contains"} ${trace.expected_text ?? ""}`.trim();
    return [
      rule ? `OCR规则: ${rule}` : "",
      `OCR实际: ${trace.actual_text ?? ""}`,
      `匹配: ${trace.matched}`,
      trace.attempts !== undefined ? `尝试: ${trace.attempts}` : "",
    ]
      .filter(Boolean)
      .join(" / ");
  }
  const error = payload?.error || trace?.error || "";
  if (error) return `错误：${typeof error === "string" ? error : JSON.stringify(error)}`;
  const detail = payload?.detail || trace?.detail || payload?.message || "";
  return detail ? String(detail) : "";
}

/**
 * 任务运行详情页：两种接入方式共用，都是基础信息、步骤时间线、事件摘要与数据结果四块。
 *
 * Returns:
 *     运行详情页元素。
 */
export default function WorkflowRunDetailPage() {
  const navigate = useNavigate();
  const { runId } = useParams();
  const [detail, setDetail] = useState(null);
  const [loading, setLoading] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);
  const [selectedEvent, setSelectedEvent] = useState(null);
  const [eventsDrawerOpen, setEventsDrawerOpen] = useState(false);
  const isSmartAccess = detail?.source === "smartaccess";

  /** 加载运行详情。 */
  async function loadDetail() {
    setLoading(true);
    try {
      const data = await fetchWorkflowRunDetail(runId);
      setDetail(data);
      setLoadFailed(false);
    } catch (error) {
      setDetail(null);
      setLoadFailed(true);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadDetail();
  }, [runId]);

  /**
   * 确认把建议关联的数据文件绑定到当前运行。
   *
   * Args:
   *     record: 数据文件记录。
   */
  async function handleBindFile(record) {
    try {
      await bindRunDataFile(runId, record.file_id);
      message.success(`已关联数据文件：${record.filename}`);
      await loadDetail();
    } catch (error) {
      message.error("数据文件关联失败，请稍后重试");
    }
  }

  /**
   * 解除数据文件与当前运行的绑定。
   *
   * Args:
   *     record: 数据文件记录。
   */
  async function handleUnbindFile(record) {
    try {
      await unbindRunDataFile(runId, record.file_id);
      message.success(`已取消关联：${record.filename}`);
      await loadDetail();
    } catch (error) {
      message.error("取消关联失败，请稍后重试");
    }
  }

  return (
    <section className="page-section">
      <PageToolbar />
      {!detail && !loading ? (
        <Empty
          description={loadFailed ? "运行详情接口暂不可用" : "未找到对应运行记录"}
          style={{ marginBottom: 16 }}
        />
      ) : null}
      <Row gutter={[16, 16]} align="stretch">
        <Col xs={24} xl={10}>
          <Card title="基础信息" loading={loading} style={{ height: "100%" }}>
            <Descriptions column={1} size="small">
              <Descriptions.Item label="运行编号">{detail?.run_id || "--"}</Descriptions.Item>
              <Descriptions.Item label="工作流名称">
                {detail?.workflow_name || "--"}
              </Descriptions.Item>
              <Descriptions.Item label="接入方式">
                <Tag color={isSmartAccess ? "blue" : "geekblue"} bordered={false}>
                  {SOURCE_LABELS[detail?.source] || detail?.source || "--"}
                </Tag>
              </Descriptions.Item>
              <Descriptions.Item label="模板">
                {detail?.template_id
                  ? `${detail.template_id}@${detail.template_version || ""}`
                  : "--"}
              </Descriptions.Item>
              <Descriptions.Item label="目标设备">
                {detail?.target_device_id || detail?.device_key || "--"}
              </Descriptions.Item>
              {isSmartAccess ? (
                <>
                  <Descriptions.Item label="锚点配置">
                    {detail?.anchor_profile || "--"}
                  </Descriptions.Item>
                  <Descriptions.Item label="SmartAccess 执行端">
                    {detail?.smartaccess_node_id || "--"}
                  </Descriptions.Item>
                </>
              ) : null}
              <Descriptions.Item label="当前状态">
                <StatusTag status={detail?.status} />
              </Descriptions.Item>
              <Descriptions.Item label="当前进度">
                {detail ? `${detail.current_step_index}/${detail.total_steps}` : "--"}
              </Descriptions.Item>
              <Descriptions.Item label="触发方式">
                {TRIGGER_LABELS[detail?.trigger_source] || detail?.trigger_source || "--"}
              </Descriptions.Item>
              <Descriptions.Item label="操作人">{detail?.operator_name || "--"}</Descriptions.Item>
              <Descriptions.Item label="开始时间">{detail?.started_at || "--"}</Descriptions.Item>
              <Descriptions.Item label="结束时间">
                {detail?.finished_at || "尚未完成"}
              </Descriptions.Item>
            </Descriptions>
          </Card>
        </Col>
        <Col xs={24} xl={14}>
          <Card
            title="步骤执行时间线"
            loading={loading}
            style={{ height: "100%" }}
            styles={{ body: { maxHeight: 420, overflowY: "auto" } }}
            extra={
              <Space>
                <Button icon={<ProfileOutlined />} onClick={() => setEventsDrawerOpen(true)}>
                  事件摘要
                </Button>
                <Button icon={<ArrowLeftOutlined />} onClick={() => navigate("/tasks/runs")}>
                  返回列表
                </Button>
                <Button icon={<ReloadOutlined />} loading={loading} onClick={loadDetail}>
                  刷新详情
                </Button>
              </Space>
            }
          >
            <RunStepTimeline steps={detail?.steps || []} />
          </Card>
        </Col>
      </Row>
      <Card
        title="数据结果"
        style={{ marginTop: 16 }}
        loading={loading}
        extra={
          <Space>
            <Tag bordered={false}>已绑定 {(detail?.data_files || []).length}</Tag>
            <Tag bordered={false}>建议关联 {(detail?.data_suggestions || []).length}</Tag>
          </Space>
        }
      >
        <Text strong style={{ display: "block", marginBottom: 8 }}>
          已绑定
        </Text>
        <Table
          size="small"
          rowKey="file_id"
          tableLayout="fixed"
          columns={buildDataFileColumns(null, handleUnbindFile)}
          dataSource={detail?.data_files || []}
          pagination={false}
          locale={{
            emptyText: <Empty description="暂无已绑定的数据文件" image={Empty.PRESENTED_IMAGE_SIMPLE} />,
          }}
        />
        <Text strong style={{ display: "block", margin: "16px 0 8px" }}>
          建议关联
        </Text>
        <Table
          size="small"
          rowKey="file_id"
          tableLayout="fixed"
          columns={buildDataFileColumns(handleBindFile)}
          dataSource={detail?.data_suggestions || []}
          pagination={false}
          locale={{
            emptyText: (
              <Empty
                description="任务时间窗内该设备新增的未绑定文件，确认后归入本次任务"
                image={Empty.PRESENTED_IMAGE_SIMPLE}
              />
            ),
          }}
        />
      </Card>
      <Drawer
        title="事件摘要"
        placement="right"
        width={560}
        open={eventsDrawerOpen}
        onClose={() => setEventsDrawerOpen(false)}
      >
        <List
          dataSource={detail?.events || []}
          locale={{ emptyText: "暂无事件记录" }}
          renderItem={(event) => {
            const stepName = resolveStepName(event, detail?.steps);
            const detailText = formatEventDetail(event);
            return (
              <List.Item>
                <Space direction="vertical" size={4} style={{ width: "100%" }}>
                  <Space style={{ justifyContent: "space-between", width: "100%" }} wrap>
                    <Space wrap>
                      <StatusTag status={event?.status || "info"} />
                      <Text strong>
                        {stepName ? `${stepName} · ` : ""}
                        {formatEventLabel(event)}
                      </Text>
                    </Space>
                    <Button type="link" size="small" onClick={() => setSelectedEvent(event)}>
                      查看数据
                    </Button>
                  </Space>
                  <Text type="secondary">{formatEventTime(event)}</Text>
                  {detailText ? (
                    <Text
                      type={event?.status === "failed" ? "danger" : "secondary"}
                      style={{ fontSize: 12, wordBreak: "break-all" }}
                    >
                      {detailText}
                    </Text>
                  ) : null}
                </Space>
              </List.Item>
            );
          }}
        />
      </Drawer>
      <Modal
        title="事件数据"
        open={Boolean(selectedEvent)}
        footer={null}
        onCancel={() => setSelectedEvent(null)}
        width={760}
      >
        <pre
          style={{
            margin: 0,
            padding: 16,
            borderRadius: 12,
            background: "#f7f8fc",
            overflowX: "auto",
            whiteSpace: "pre-wrap",
            wordBreak: "break-word",
            fontSize: 13,
            lineHeight: 1.6,
          }}
        >
          {formatEventJson(selectedEvent)}
        </pre>
      </Modal>
    </section>
  );
}
```

- [ ] **Step 3: 构建检查**

Run: `cd E:/github_project/SpecLabOS/frontend && npm run build`
Expected: 最后一行是 `✓ built in …`，没有 `error`。

- [ ] **Step 4: 提交**

```bash
cd E:/github_project/SpecLabOS && git add frontend/src/pages/WorkflowRunsPage.jsx frontend/src/pages/WorkflowRunDetailPage.jsx
git commit -m "任务运行列表与运行详情对两种接入方式统一" -m "- 任务列表合并展示 API 接入与 SmartAccess 接入的任务，可按接入方式筛选，显示所属模板
- 运行详情统一为基础信息、步骤时间线、事件摘要与数据结果四块，SmartAccess 专有的字段只在它的任务里出现"
```

---

### Task 18: 路由、菜单、旧页面清理与 README

**Files:**
- Modify: `frontend/src/pages/TaskCenterPage.jsx`（整个文件重写）
- Modify: `frontend/src/services/workflowApi.js`（整个文件重写，去掉即编即跑）
- Modify: `frontend/src/router.jsx`（整个文件重写）
- Modify: `frontend/src/layout/AppSidebar.jsx`（替换 `BASE_MENU_ITEMS`）
- Modify: `frontend/src/layout/AppHeader.jsx`（改三处说明文字，删一处）
- Delete: `frontend/src/pages/WorkflowCenterPage.jsx`、`WorkflowBuilderPage.jsx`、`SmartAccessTemplatesPage.jsx`、`SmartAccessRunsPage.jsx`、`frontend/src/components/WorkflowStepForm.jsx`、`WorkflowStepList.jsx`
- Modify: `README.md`

- [ ] **Step 1: 重写任务中心页**

把 `frontend/src/pages/TaskCenterPage.jsx` 整个文件替换成：

```jsx
import React from "react";
import { Tabs } from "antd";
import { useNavigate, useParams } from "react-router-dom";

import ExternalExperimentDispatchesPage from "./ExternalExperimentDispatchesPage";
import WorkflowRunsPage from "./WorkflowRunsPage";

const TASK_TABS = [
  {
    key: "runs",
    label: "任务运行",
    children: <WorkflowRunsPage />
  },
  {
    key: "external-experiment-dispatches",
    label: "外部实验任务",
    children: <ExternalExperimentDispatchesPage />
  }
];

/**
 * 任务中心页。
 *
 * Returns:
 *     通过子页签统一承载任务运行与外部实验任务。
 */
export default function TaskCenterPage() {
  const navigate = useNavigate();
  const { tabKey } = useParams();
  const activeKey = TASK_TABS.some((tab) => tab.key === tabKey)
    ? tabKey
    : TASK_TABS[0].key;

  /**
   * 切换任务中心子页签。
   *
   * Args:
   *     nextKey: 目标子页签标识。
   */
  function handleTabChange(nextKey) {
    navigate(`/tasks/${nextKey}`);
  }

  return (
    <section className="page-section">
      <Tabs
        activeKey={activeKey}
        onChange={handleTabChange}
        items={TASK_TABS.map((tab) => ({
          key: tab.key,
          label: tab.label,
          children: tab.children
        }))}
        destroyInactiveTabPane
      />
    </section>
  );
}
```

- [ ] **Step 2: 清掉即编即跑的接口函数**

把 `frontend/src/services/workflowApi.js` 整个文件替换成：

```js
import { http } from "./http";

/**
 * 获取运行记录列表，API 接入与 SmartAccess 接入的任务都在里面。
 *
 * Args:
 *     filters: 查询筛选条件，keyword、status、source。
 *
 * Returns:
 *     运行记录列表。
 */
export async function fetchWorkflowRuns(filters = {}) {
  const response = await http.get("/api/workflow-runs", {
    params: {
      keyword: filters.keyword || undefined,
      status: filters.status && filters.status !== "all" ? filters.status : undefined,
      source: filters.source && filters.source !== "all" ? filters.source : undefined,
    },
  });
  return response.data.items || [];
}

/**
 * 获取运行详情。
 *
 * Args:
 *     runId: 运行编号。
 *
 * Returns:
 *     单条运行详情。
 */
export async function fetchWorkflowRunDetail(runId) {
  const response = await http.get(`/api/workflow-runs/${runId}`);
  return response.data;
}

/**
 * 基于工作流模板创建一次运行。
 *
 * Args:
 *     payload: { template_id, template_version, runtime_inputs }。
 *
 * Returns:
 *     { run_id, status }。
 */
export async function createWorkflowRun({
  template_id,
  template_version,
  runtime_inputs = {},
}) {
  const response = await http.post("/api/workflow-runs", {
    template_id,
    template_version,
    runtime_inputs,
  });
  return response.data;
}

/**
 * 把数据文件绑定到任务运行。
 *
 * Args:
 *     runId: 运行编号。
 *     fileId: 数据文件 ID。
 *
 * Returns:
 *     绑定后的文件信息。
 */
export async function bindRunDataFile(runId, fileId) {
  const response = await http.post(`/api/workflow-runs/${runId}/data-bindings`, {
    file_id: fileId,
  });
  return response.data;
}

/**
 * 解除数据文件与任务运行的绑定。
 *
 * Args:
 *     runId: 运行编号。
 *     fileId: 数据文件 ID。
 *
 * Returns:
 *     解绑后的文件信息。
 */
export async function unbindRunDataFile(runId, fileId) {
  const response = await http.delete(
    `/api/workflow-runs/${runId}/data-bindings/${fileId}`
  );
  return response.data;
}
```

- [ ] **Step 3: 重写路由**

把 `frontend/src/router.jsx` 整个文件替换成：

```jsx
import React, { Suspense, lazy } from "react";
import { createBrowserRouter, Navigate, useLocation, useParams } from "react-router-dom";

import { useAuth } from "./auth/AuthContext";
import AppShell from "./layout/AppShell";

const DeviceMonitorPage = lazy(() => import("./pages/DeviceMonitorPage"));
const WorkflowTemplatesPage = lazy(() => import("./pages/WorkflowTemplatesPage"));
const TaskCenterPage = lazy(() => import("./pages/TaskCenterPage"));
const WorkflowRunDetailPage = lazy(() => import("./pages/WorkflowRunDetailPage"));
const SmartDataHubOverviewPage = lazy(() => import("./pages/SmartDataHubOverviewPage"));
const SystemLogsPage = lazy(() => import("./pages/SystemLogsPage"));
const ToolsPage = lazy(() => import("./pages/ToolsPage"));
const InstructionParserTab = lazy(() => import("./pages/InstructionParserTab"));
const ScienceDataAssistant = lazy(() => import("./pages/ScienceDataAssistant"));
const LoginPage = lazy(() => import("./pages/LoginPage"));
const RegisterPage = lazy(() => import("./pages/RegisterPage"));
const DevicePermissionsPage = lazy(() => import("./pages/admin/DevicePermissionsPage"));
const SmartAccessCanvasPage = lazy(() => import("./pages/SmartAccessCanvasPage"));
const DeviceCanvasPage = lazy(() => import("./pages/DeviceCanvasPage"));

/**
 * 页面懒加载包装组件。
 *
 * Args:
 *     children: 需要在路由中渲染的页面组件。
 *
 * Returns:
 *     带有最小加载占位的页面内容。
 */
function withSuspense(children) {
  return (
    <Suspense
      fallback={
        <section className="page-section">
          <p className="page-subheading">页面加载中...</p>
        </section>
      }
    >
      {children}
    </Suspense>
  );
}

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

/**
 * 访客页面守卫。
 *
 * Args:
 *     children: 登录或注册页面。
 *
 * Returns:
 *     未登录时返回子页面，已登录时回到首页。
 */
function GuestOnly({ children }) {
  const { initialized, isAuthenticated } = useAuth();

  if (!initialized) {
    return (
      <section className="auth-loading">
        <p>正在校验登录状态...</p>
      </section>
    );
  }
  if (isAuthenticated) {
    return <Navigate to="/" replace />;
  }
  return children;
}

/**
 * 管理员页面守卫。
 *
 * Args:
 *     children: 仅管理员可访问的页面。
 *
 * Returns:
 *     已登录且为管理员时返回子页面,否则回到首页。
 */
function RequireAdmin({ children }) {
  const { initialized, isAuthenticated, user } = useAuth();

  if (!initialized) {
    return (
      <section className="auth-loading">
        <p>正在校验登录状态...</p>
      </section>
    );
  }
  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }
  if (user?.role !== "admin") {
    return <Navigate to="/" replace />;
  }
  return children;
}

/**
 * 把旧的 SmartAccess 运行详情地址转到统一的运行详情页。
 *
 * Returns:
 *     重定向到 /runs/:runId。
 */
function RedirectRunDetail() {
  const { runId } = useParams();
  return <Navigate to={`/runs/${runId}`} replace />;
}

export const router = createBrowserRouter([
  {
    path: "/login",
    element: withSuspense(
      <GuestOnly>
        <LoginPage />
      </GuestOnly>
    )
  },
  {
    path: "/register",
    element: withSuspense(
      <GuestOnly>
        <RegisterPage />
      </GuestOnly>
    )
  },
  {
    path: "/",
    element: <ProtectedShell />,
    children: [
      { index: true, element: withSuspense(<DeviceMonitorPage />) },
      { path: "workflows", element: <Navigate to="/workflows/templates" replace /> },
      { path: "workflows/local-builder", element: <Navigate to="/workflows/templates" replace /> },
      { path: "workflows/smartaccess-templates", element: <Navigate to="/workflows/templates" replace /> },
      { path: "workflows/templates", element: withSuspense(<WorkflowTemplatesPage />) },
      { path: "tasks", element: <Navigate to="/tasks/runs" replace /> },
      { path: "tasks/device-runs", element: <Navigate to="/tasks/runs" replace /> },
      { path: "tasks/orchestration-runs", element: <Navigate to="/tasks/runs" replace /> },
      { path: "tasks/smartaccess-runs", element: <Navigate to="/tasks/runs" replace /> },
      {
        path: "tasks/:tabKey",
        element: withSuspense(<TaskCenterPage />)
      },
      {
        path: "smartaccess/runs/:runId",
        element: <RedirectRunDetail />
      },
      { path: "smartaccess/templates", element: <Navigate to="/workflows/templates" replace /> },
      { path: "smartaccess/runs", element: <Navigate to="/tasks/runs" replace /> },
      { path: "runs", element: <Navigate to="/tasks/runs" replace /> },
      {
        path: "runs/:runId",
        element: withSuspense(<WorkflowRunDetailPage />)
      },
      { path: "data", element: <Navigate to="/data/smartdatahub" replace /> },
      { path: "data/smartdatahub", element: withSuspense(<SmartDataHubOverviewPage />) },
      { path: "logs", element: withSuspense(<SystemLogsPage />) },
      {
        path: "tools",
        element: withSuspense(<ToolsPage />),
        children: [
          {
            path: "instruction-parser",
            element: withSuspense(<InstructionParserTab />)
          },
          {
            path: "science-data-assistant",
            element: withSuspense(<ScienceDataAssistant />)
          }
        ]
      },
      {
        path: "admin/device-permissions",
        element: (
          <RequireAdmin>
            {withSuspense(<DevicePermissionsPage />)}
          </RequireAdmin>
        )
      }
    ]
  },
  {
    path: "/smartaccess-canvas/:templateId/:version?/:mode?",
    element: (
      <RequireAuth>{withSuspense(<SmartAccessCanvasPage />)}</RequireAuth>
    ),
  },
  {
    path: "/device-canvas/:templateId/:version?/:mode?",
    element: (
      <RequireAuth>{withSuspense(<DeviceCanvasPage />)}</RequireAuth>
    ),
  },
]);
```

- [ ] **Step 4: 改侧边栏菜单**

打开 `frontend/src/layout/AppSidebar.jsx`。把从 `const BASE_MENU_ITEMS = [` 到它对应的 `];`（`const ADMIN_MENU_ITEMS` 之前）整段替换成：

```jsx
const BASE_MENU_ITEMS = [
  {
    key: "/",
    icon: <DashboardOutlined />,
    label: "设备监控"
  },
  {
    key: "/workflows/templates",
    icon: <ClusterOutlined />,
    label: "工作流中心"
  },
  {
    key: "/tasks",
    icon: <AppstoreOutlined />,
    label: "任务中心",
    children: [
      {
        key: "/tasks/runs",
        label: "任务运行"
      },
      {
        key: "/tasks/external-experiment-dispatches",
        label: "外部实验任务"
      }
    ]
  },
  {
    key: "/data/smartdatahub",
    icon: <DatabaseOutlined />,
    label: "数据中心"
  },
  {
    key: "/logs",
    icon: <FileSearchOutlined />,
    label: "设备日志"
  },
  {
    key: "/tools",
    icon: <ToolOutlined />,
    label: "工具服务",
    children: [
      {
        key: "/tools/instruction-parser",
        label: "树脂合成指令解析"
      },
      {
        key: "/tools/science-data-assistant",
        label: "科学数据助手"
      }
    ]
  }
];
```

- [ ] **Step 5: 改顶栏的说明文字**

打开 `frontend/src/layout/AppHeader.jsx`。把这三项：

```jsx
  {
    match: (pathname) => pathname.startsWith("/workflows"),
    title: "工作流中心",
    subtitle: "统一管理本地工作流编排与 SmartAccess 模板。"
  },
  {
    match: (pathname) => pathname.startsWith("/tasks"),
    title: "任务中心",
    subtitle: "统一查看编排任务、SmartAccess 远程任务和外部实验任务。"
  },
```

改成：

```jsx
  {
    match: (pathname) => pathname.startsWith("/workflows"),
    title: "工作流中心",
    subtitle: "统一管理 API 接入与 SmartAccess 接入的工作流模板。"
  },
  {
    match: (pathname) => pathname.startsWith("/tasks"),
    title: "任务中心",
    subtitle: "统一查看任务运行与外部实验任务。"
  },
```

把

```jsx
  {
    match: (pathname) => pathname.startsWith("/runs/"),
    title: "运行详情",
    subtitle: "查看工作流执行明细、步骤时间线与接口响应结果。"
  },
```

改成：

```jsx
  {
    match: (pathname) => pathname.startsWith("/runs/"),
    title: "运行详情",
    subtitle: "查看任务执行明细、步骤时间线、事件记录与数据结果。"
  },
```

把这一项整项删掉（旧的 SmartAccess 运行详情地址已经重定向）：

```jsx
  {
    match: (pathname) => pathname.startsWith("/smartaccess/runs/"),
    title: "SmartAccess 运行详情",
    subtitle: "查看 SmartAccess 远程任务执行明细、步骤时间线与事件记录。"
  },
```

- [ ] **Step 6: 删除被取代的页面与组件**

```bash
cd E:/github_project/SpecLabOS && git rm -q frontend/src/pages/WorkflowCenterPage.jsx frontend/src/pages/WorkflowBuilderPage.jsx frontend/src/pages/SmartAccessTemplatesPage.jsx frontend/src/pages/SmartAccessRunsPage.jsx frontend/src/components/WorkflowStepForm.jsx frontend/src/components/WorkflowStepList.jsx
```

- [ ] **Step 7: 构建检查**

Run: `cd E:/github_project/SpecLabOS/frontend && npm run build`
Expected: 最后一行是 `✓ built in …`，没有 `error`。如果报 `Could not resolve` 类的错误，说明还有地方引用了被删掉的文件，按报错里列出的文件清掉引用。

- [ ] **Step 8: 更新 README**

打开 `README.md`。

把 `## 当前接口状态` 一节（从这一行到 `- 当接口不可用或字段尚未完全对齐时…` 为止）替换成：

```markdown
## 当前接口状态

- 工作流模板与画布：
  - `GET /api/workflow-templates`（API 模板与 SmartAccess 模板的统一列表）
  - `GET`、`DELETE /api/workflow-templates/{template_id}/versions/{template_version}`
  - `POST /api/workflow-canvas/validate`、`POST /api/workflow-canvas/save`
  - `GET /api/devices/{device_key}/catalog`（设备能力目录）
- 任务：
  - `GET`、`POST /api/workflow-runs`（列表；基于模板创建运行）
  - `GET /api/workflow-runs/{run_id}`
  - `POST /api/workflow-runs/{run_id}/data-bindings`、`DELETE /api/workflow-runs/{run_id}/data-bindings/{file_id}`
- 其它：`GET /api/devices`、`GET /api/logs`、`POST /api/workflows`（即编即跑的旧接口，保留）
```

在 `### 画布编排（云端创建工作流）` 一节之后、`## SmartDataHub 数据入库` 之前插入：

```markdown
### 设备工作流画布（API 接入设备）

API 接入的设备也能用画布编排：选一台设备，把它的能力拖成一条线、配好参数，保存为带版本的工作流模板，再从模板下发运行。

- 入口：工作流中心「新建工作流」，选设备窗口里「API 接入」和「SmartAccess 接入」都能选。
- 节点库按设备的能力目录生成：历史接口设备是一组「设备能力」；标准接口设备分任务、控制、查询三组，每个任务类型一个节点。两种设备都另有一个「等待」节点。
- 节点的步骤编号就是步骤 ID（如 `step-3`），固定不变。参数值可以引用前面步骤的结果，写法是 `${step-3.task_id}`，字符串和数字输入框旁有「引用」按钮。
- 参数里写 `{input}` 的，下发时弹窗填写。
- 保存规则与 SmartAccess 画布相同：每次保存生成新版本，旧版本不覆盖。设备能力目录变了，模板在列表里标「待复核」，下发前会被拦下。
- 任务节点默认等到设备任务完成再继续，可设轮询间隔、最长等待与超时后是否停止任务。

### 标准接口设备接入

按《实验室设备接入 API 标准》（`docs/device-access-api-standard.md`）实现的设备，只需要加一份配置，不用写设备模块。

1. 复制 `backend/app/device_integrations/_standard_api_template/device.yaml` 到 `backend/app/device_integrations/<设备目录>/device.yaml`，填好 `vendor`、`category` 和实例信息。
2. 设备的真实地址放在不入库的 `config/devices.yaml` 里（`devices.items.<设备ID>.endpoints.base_url`），令牌放在环境变量里，变量名写在 `auth_token_env`。
3. 重启后端，设备出现在选设备窗口，平台会按 vendor 自动登记一组标准能力（`task_create`、`task_status`、`task_results` 等）。

开发自测可以用模拟标准设备（不随主服务启动）：

```powershell
cd backend
conda run -n SpecLabOS python -m mock_devices.standard_device --port 8021
```
```

再把 README 里指代旧页面入口的两处改掉。

把

```markdown
- 模板查看入口：前端“SmartAccess 模板”页
```

改成：

```markdown
- 模板查看入口：前端「工作流中心 → 工作流模板」页
```

把

```markdown
SmartAccess 模板页新增「新建」入口，进入全屏画板用拖拽方式编排工作流：
```

改成：

```markdown
工作流模板页的「新建工作流」入口先选设备，选 SmartAccess 接入的设备后进入全屏画板，用拖拽方式编排工作流：
```

改完后在 README 里搜索「本地编排」「编排任务」「SmartAccess 任务」，确认已经没有指代页面入口的句子。

- [ ] **Step 9: 最终检查**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest -q`
Expected: `284 passed`

Run: `cd E:/github_project/SpecLabOS/frontend && npm run build`
Expected: 最后一行是 `✓ built in …`，没有 `error`。

- [ ] **Step 10: 提交**

```bash
cd E:/github_project/SpecLabOS && git add frontend/src/pages frontend/src/components frontend/src/services/workflowApi.js frontend/src/router.jsx frontend/src/layout README.md
git commit -m "工作流中心与任务中心统一，移除表单式本地编排" -m "- 工作流中心指向统一的模板列表，任务中心改为任务运行与外部实验任务两个页签
- 旧地址全部重定向到新页面
- README 补充设备工作流画布与标准接口设备接入的说明"
```

---

## 收尾

- 版本号不在功能分支上改。合入 `develop` 时把 `frontend/package.json` 的版本从 1.7.0 升到 1.8.0，并同步 `frontend/src/layout/AppSidebar.jsx` 里显示的版本文字。
- 提交前确认 `git status` 里没有把 `docs/` 下的 Word 临时文件、根目录的 `test.py` 和 `uv.lock` 带进提交。

# 设备网关（API 设备接入服务） Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 新增独立的设备网关服务，把没按 SLS-PR-01 实现的 API 设备包成标准接口；Raman 作为试点迁入，平台从网关发现设备，并用一个通用的同步任务接口取代设备专属接口。

**Architecture:** 仓库根目录新增 `device-gateway/`，一台设备一个设备包（继承统一基类，一种任务类型一个方法）。网关给每台设备开一个标准入口 `/d/{device_id}/api/v1/…`，另提供设备清单接口。平台复用现有的标准适配器，只新增"设备发现同步"和"同步执行任务"两个机制；Raman 迁走后，平台里它的专属代码全部删除。

**Tech Stack:** Python 3.12、FastAPI 0.115.0、Pydantic 2.9.2、PyYAML 6.0.2、requests 2.33.1、jsonschema 4.26.0、SQLite（标准库）、pytest 8.3.3；前端 React 18 + Vite 5（只改一个接口函数和一个表单）。

**Spec:** `docs/superpowers/specs/2026-12-11-device-gateway-design.md`

## Global Constraints

- 分支就是当前所在的 `feature/device-canvas-workflow`（项目负责人 2026-12-11 决定：设备网关与画布编排在同一条分支上做完、一起合入，不另切分支）。不要在 `develop` 上直接提交。开始前用 `git branch --show-current` 确认分支名。
- 网关的命令一律走 conda 环境：`cd E:/github_project/SpecLabOS/device-gateway && conda run -n SpecLabOS python -m pytest -q`。
- 后端的命令一律走 conda 环境：`cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest -q`。改动前的基线是 306 passed。
- 前端只做构建检查：`cd E:/github_project/SpecLabOS/frontend && npm run build`。不写前端自动化测试，也不做浏览器走查。
- 不连真实设备。完整流程与真机验收由项目负责人负责。
- 函数注释用中文：功能说明加 `Args:`、`Returns:`，没有参数或返回值时只写功能说明。JS 和 JSX 沿用现有文件的 JSDoc 风格。
- 类里的方法顺序是 `__init__`、魔术方法、静态方法、类方法、公开方法、私有方法；用不到实例的函数写成 `@staticmethod`。
- 提交消息是中文标题加要点列表，不加任何 AI 署名，也不加 Co-Authored-By。
- 网关不新增第三方包，依赖版本与后端一致。
- 不抄 Uni-Lab-OS 的代码（它是 GPL-3.0）。
- 固定值：网关默认端口 8030；设备入口前缀 `/d/{device_id}/api/v1`；网关级接口 `/api/v1/health` 与 `/api/v1/devices`；任务 ID 是 `T-` 加 12 位大写十六进制；重启错误是 `{"code": "E-GATEWAY-01", "message": "网关重启，任务被中断"}`；能力声明固定为 `task.create`、`task.stop`、`task.start`、`task.list`；平台配置节是 `gateway.url`、`gateway.token_env`（默认 `DEVICE_GATEWAY_TOKEN`）、`gateway.sync_interval_seconds`（默认 60）。
- 设备包只依赖 `gateway.device_base`、`gateway.envelope`、`gateway.errors` 三个模块，包内其它模块用相对导入。
- Raman 以外的设备不在本计划里迁移，它们的内置模块保持原样。

## Review Focus

以下是设计文档没有明说、但用户很可能遇到的情况。每一项都在负责该代码的任务里配了测试。

1. 同一台设备两个请求同时创建任务：期望只有一个成功，另一个返回 41002，不能两个都进入执行。测试 `test_concurrent_create_leaves_single_running_task` 在 Task 3。
2. 停止请求到达时任务正卡在一次调用里：期望停止接口 3 秒内返回，任务最终落到 CANCELED 或它原本的终态，不能永远停在 RUNNING，设备也不能一直被判忙。测试 `test_stop_running_task_returns_fast_and_ends_canceled` 在 Task 3。
3. 网关在任务执行中被重启：期望重启后这条任务是 FAILED 且带原因，并且设备可以接新任务。测试 `test_recover_after_restart_marks_unfinished_failed` 在 Task 3。
4. 设备包在 `get_status` 里抛了未预期异常：期望状态接口返回 50001，同一台设备的其它接口与其它设备照常。测试 `test_status_unexpected_error_maps_to_50001_without_breaking_others` 在 Task 4。
5. 平台同步时网关返回了半截清单（有条目缺字段）：期望缺字段的条目被跳过并记日志，其余设备正常注册，同步不崩。测试 `test_sync_skips_malformed_entries_and_registers_the_rest` 在 Task 8。

---

## File Structure

网关（`device-gateway/`，全部新建）：

| 文件 | 职责 |
| --- | --- |
| `requirements.txt` | 依赖清单，都是后端已有的包 |
| `.gitignore` | 忽略真实配置与账本文件 |
| `conftest.py` | 让测试按顶层包名导入网关代码 |
| `main.py` | uvicorn 入口 |
| `gateway/__init__.py` | 包标识 |
| `gateway/config.py` | 配置模型与加载校验 |
| `gateway/envelope.py` | 统一包络、业务码、`ApiError` |
| `gateway/errors.py` | `DeviceError`、`DeviceUnreachable`、`TaskCanceled` |
| `gateway/device_base.py` | 设备基类、`TaskContext`、`@task_type` |
| `gateway/loader.py` | 扫描、导入并实例化设备包 |
| `gateway/store.py` | SQLite 任务账本 |
| `gateway/tasks.py` | 任务管理器 |
| `gateway/routes.py` | 每台设备的标准接口路由与设备清单条目 |
| `gateway/app.py` | 应用装配、鉴权、错误处理、到期清理线程 |
| `devices/_template/` | 设备包模板，不被扫描加载 |
| `devices/raman/` | Raman 设备包：`device.yaml`、`device.py`、`vendor.py`、`simulator.py`、`tests/` |
| `config/gateway.example.yaml` | 配置样例 |
| `tests/support.py` | 测试辅助：写配置、复制模板包、装配应用、假的厂商服务 |
| `tests/test_*.py` | 框架测试与标准一致性测试 |

平台（`backend/`）：

| 文件 | 动作 |
| --- | --- |
| `app/core/config.py` | 修改：新增 `GatewaySettings`；删除 `RamanApiSettings` |
| `app/domain/device.py` | 修改：新增 `display_order` |
| `app/adapters/standard_onboarding.py` | 新建：登记一台标准设备实例的共用函数 |
| `app/device_integrations/__init__.py` | 修改：标准设备改走共用函数 |
| `app/services/gateway_sync_service.py` | 新建：设备发现同步 |
| `app/runners/gateway_sync_runner.py` | 新建：同步线程 |
| `app/runtime.py`、`app/api/app_factory.py` | 修改：装配与启停 |
| `app/services/device_service.py` | 修改：排序优先用 `display_order`，顺序表删掉 Raman |
| `app/services/device_status_service.py` | 修改：删除 Raman 探活分支 |
| `app/schemas/device.py` | 修改：删除 `CameraFocusRequest`，新增 `DeviceTaskRunRequest` |
| `app/api/routes/devices.py` | 修改：删除镜头对焦接口，新增同步执行任务接口 |
| `app/devices/__init__.py`、`app/devices/raman_device.py` | 修改、删除 |

前端：`frontend/src/services/deviceApi.js`、`frontend/src/components/deviceCanvas/RamanCaptureField.jsx`。

文档：`device-gateway/README.md`、根目录 `README.md`。

---

## 网关

### Task 1: 网关骨架、配置与统一包络

**Files:**
- Create: `device-gateway/requirements.txt`
- Create: `device-gateway/.gitignore`
- Create: `device-gateway/conftest.py`
- Create: `device-gateway/gateway/__init__.py`
- Create: `device-gateway/gateway/config.py`
- Create: `device-gateway/gateway/envelope.py`
- Create: `device-gateway/gateway/errors.py`
- Create: `device-gateway/config/gateway.example.yaml`
- Create: `device-gateway/tests/__init__.py`
- Create: `device-gateway/tests/support.py`
- Test: `device-gateway/tests/test_config.py`、`device-gateway/tests/test_envelope.py`

**Interfaces:**
- Consumes: 无。
- Produces:
  - `gateway.config`：`GatewayConfig`（字段 `server`、`auth`、`store`、`devices`）、`DeviceInstanceConfig`（字段 `package`、`name`、`location`、`display_order`、`enabled`、`sim`、`timeout_seconds`、`status_timeout_seconds`、`endpoints`）、`ConfigError`、`load_config(path: str | Path | None = None) -> GatewayConfig`、`CONFIG_PATH_ENV`（值是 `DEVICE_GATEWAY_CONFIG`）。
  - `gateway.envelope`：`HTTP_STATUS_BY_CODE: dict[int, int]`、`ApiError(message: str, *, code: int = 50001)`、`now_text() -> str`、`ok(data=None) -> dict`、`error_body(code: int, message: str = "") -> dict`。
  - `gateway.errors`：`DeviceError(message: str, *, code: str = "E-DEVICE-01")`、`DeviceUnreachable(message: str)`、`TaskCanceled`。
  - `tests.support`：`ROOT_DIR`、`TEMPLATE_DIR`、`write_config(path: Path, devices: dict | None = None, *, token_env: str = "", store_path: str = ":memory:") -> Path`。

- [x] **Step 1: 建目录与依赖清单**

新建 `device-gateway/requirements.txt`：

```text
fastapi==0.115.0
uvicorn==0.30.6
pydantic==2.9.2
PyYAML==6.0.2
requests==2.33.1
jsonschema==4.26.0
pytest==8.3.3
```

新建 `device-gateway/.gitignore`：

```text
config/gateway.yaml
data/
__pycache__/
.pytest_cache/
```

新建 `device-gateway/gateway/__init__.py`，内容只有一行文档字符串：

```python
"""SpecLabOS 设备网关。"""
```

新建 `device-gateway/conftest.py`：

```python
"""设备网关测试的公共配置：让测试按顶层包名导入网关代码。"""

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
```

新建 `device-gateway/tests/__init__.py`，内容只有一行文档字符串 `"""设备网关的框架测试。"""`。

新建 `device-gateway/config/gateway.example.yaml`：

```yaml
# 设备网关配置样例。复制为 config/gateway.yaml 后填写，真实配置不入库。
server:
  host: 0.0.0.0
  port: 8030
auth:
  # 存放访问令牌的环境变量名；为空时不校验，仅限开发环境
  token_env: DEVICE_GATEWAY_TOKEN
store:
  # SQLite 文件路径；目录不存在时会自动创建
  path: data/gateway.sqlite3
  # 已结束任务的保留天数
  retention_days: 7
devices:
  raman_2278:
    package: raman
    name: raman_2278
    location: A-118
    display_order: 4
    sim: false
    timeout_seconds: 60
    status_timeout_seconds: 2
    endpoints:
      capture_base_url: http://127.0.0.1:7001
      result_base_url: http://127.0.0.1:7002
```

Run: `cd E:/github_project/SpecLabOS/device-gateway && conda run -n SpecLabOS python -c "import fastapi, uvicorn, pydantic, yaml, requests, jsonschema; print('依赖齐全')"`
Expected: 输出 `依赖齐全`。

- [x] **Step 2: 写失败的测试**

新建 `device-gateway/tests/support.py`：

```python
"""测试辅助：写配置、复制模板包、装配应用、起假的厂商服务。"""

from pathlib import Path

import yaml

ROOT_DIR = Path(__file__).resolve().parent.parent
TEMPLATE_DIR = ROOT_DIR / "devices" / "_template"


def write_config(
    path: Path,
    devices: dict | None = None,
    *,
    token_env: str = "",
    store_path: str = ":memory:",
) -> Path:
    """写一份网关配置文件。

    Args:
        path: 配置文件路径。
        devices: devices 一节的内容。
        token_env: 存放访问令牌的环境变量名。
        store_path: 任务账本路径，默认用内存库。

    Returns:
        配置文件路径。
    """
    content = {
        "server": {"host": "127.0.0.1", "port": 8030},
        "auth": {"token_env": token_env},
        "store": {"path": store_path, "retention_days": 7},
        "devices": devices or {},
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(content, allow_unicode=True), encoding="utf-8")
    return path
```

新建 `device-gateway/tests/test_config.py`：

```python
"""网关配置测试。"""

from pathlib import Path

import pytest

from gateway.config import ConfigError, load_config

from tests.support import write_config


def test_load_config_reads_devices(tmp_path: Path) -> None:
    """读出设备实例配置，没写的字段取默认值。"""
    config_file = write_config(
        tmp_path / "gateway.yaml",
        {"raman_2278": {"package": "raman", "endpoints": {"capture_base_url": "http://127.0.0.1:7001"}}},
    )

    config = load_config(config_file)

    assert config.server.port == 8030
    assert config.store.retention_days == 7
    instance = config.devices["raman_2278"]
    assert instance.package == "raman"
    assert instance.enabled is True
    assert instance.sim is False
    assert instance.timeout_seconds == 30.0
    assert instance.endpoints == {"capture_base_url": "http://127.0.0.1:7001"}


def test_load_config_reports_missing_required_field(tmp_path: Path) -> None:
    """实例没写 package 时报错，并指出是哪个字段。"""
    config_file = write_config(tmp_path / "gateway.yaml", {"demo": {"name": "示例"}})

    with pytest.raises(ConfigError) as exc_info:
        load_config(config_file)

    assert "devices.demo.package" in str(exc_info.value)


def test_load_config_rejects_unknown_field(tmp_path: Path) -> None:
    """写了不认识的字段时报错，避免拼错字段名后静默失效。"""
    config_file = write_config(
        tmp_path / "gateway.yaml", {"demo": {"package": "demo", "endpoint": {"a": "b"}}}
    )

    with pytest.raises(ConfigError) as exc_info:
        load_config(config_file)

    assert "devices.demo.endpoint" in str(exc_info.value)


def test_load_config_missing_file(tmp_path: Path) -> None:
    """配置文件不存在时报错。"""
    with pytest.raises(ConfigError) as exc_info:
        load_config(tmp_path / "no-such.yaml")

    assert "找不到网关配置文件" in str(exc_info.value)


def test_load_config_uses_env_path(tmp_path: Path, monkeypatch) -> None:
    """没传路径时读环境变量 DEVICE_GATEWAY_CONFIG 指向的文件。"""
    config_file = write_config(tmp_path / "env.yaml", {"demo": {"package": "demo"}})
    monkeypatch.setenv("DEVICE_GATEWAY_CONFIG", str(config_file))

    assert load_config().devices["demo"].package == "demo"


def test_load_config_rejects_non_mapping(tmp_path: Path) -> None:
    """配置顶层不是对象时报错。"""
    config_file = tmp_path / "gateway.yaml"
    config_file.write_text("- a\n- b\n", encoding="utf-8")

    with pytest.raises(ConfigError) as exc_info:
        load_config(config_file)

    assert "顶层必须是对象" in str(exc_info.value)
```

新建 `device-gateway/tests/test_envelope.py`：

```python
"""统一包络与业务错误码测试。"""

import pytest

from gateway.envelope import HTTP_STATUS_BY_CODE, ApiError, error_body, ok


def test_ok_wraps_data() -> None:
    """成功包络带上业务码 0、数据与时间。"""
    body = ok({"a": 1})

    assert body["code"] == 0
    assert body["message"] == "ok"
    assert body["data"] == {"a": 1}
    assert body["timestamp"]


def test_error_body_keeps_message() -> None:
    """失败包络保留传入的中文说明。"""
    body = error_body(40901, "状态冲突：任务已是终态 COMPLETED")

    assert body == {
        "code": 40901,
        "message": "状态冲突：任务已是终态 COMPLETED",
        "data": None,
        "timestamp": body["timestamp"],
    }


def test_error_body_falls_back_to_default_message() -> None:
    """没给说明时用业务码对应的默认中文说明。"""
    assert error_body(41002)["message"] == "设备忙"
    assert error_body(50999)["message"] == "设备返回错误"


@pytest.mark.parametrize(
    "code, http_status",
    [
        (40001, 400),
        (40101, 401),
        (40301, 403),
        (40401, 404),
        (40901, 409),
        (41001, 405),
        (41002, 409),
        (42001, 422),
        (50001, 500),
    ],
)
def test_business_code_maps_to_http_status(code: int, http_status: int) -> None:
    """每个标准业务码都对应标准 2.4 节规定的 HTTP 状态码。"""
    assert HTTP_STATUS_BY_CODE[code] == http_status


def test_api_error_carries_code() -> None:
    """接口错误带着业务码与中文说明。"""
    error = ApiError("设备正在执行任务 T-1", code=41002)

    assert error.code == 41002
    assert error.message == "设备正在执行任务 T-1"
```

- [x] **Step 3: 运行测试，确认失败**

Run: `cd E:/github_project/SpecLabOS/device-gateway && conda run -n SpecLabOS python -m pytest -q tests/test_config.py tests/test_envelope.py`
Expected: FAIL，报 `ModuleNotFoundError: No module named 'gateway.config'`。

- [x] **Step 4: 实现配置、包络与异常类型**

新建 `device-gateway/gateway/config.py`：

```python
"""设备网关配置。"""

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "gateway.yaml"
CONFIG_PATH_ENV = "DEVICE_GATEWAY_CONFIG"


class ServerConfig(BaseModel):
    """服务监听配置。"""

    model_config = ConfigDict(extra="forbid")

    host: str = "0.0.0.0"
    port: int = Field(default=8030, ge=1, le=65535)


class AuthConfig(BaseModel):
    """鉴权配置。"""

    model_config = ConfigDict(extra="forbid")

    # 存放访问令牌的环境变量名；为空时不校验，仅限开发环境
    token_env: str = ""


class StoreConfig(BaseModel):
    """任务账本配置。"""

    model_config = ConfigDict(extra="forbid")

    # SQLite 文件路径，":memory:" 表示只用内存
    path: str = "data/gateway.sqlite3"
    retention_days: int = Field(default=7, ge=1)


class DeviceInstanceConfig(BaseModel):
    """一台设备实例的配置。"""

    model_config = ConfigDict(extra="forbid")

    # 对应 devices/ 下的设备包目录名
    package: str
    name: str = ""
    location: str = ""
    display_order: int | None = None
    enabled: bool = True
    sim: bool = False
    timeout_seconds: float = Field(default=30.0, gt=0)
    status_timeout_seconds: float | None = Field(default=None, gt=0)
    endpoints: dict[str, str] = Field(default_factory=dict)


class GatewayConfig(BaseModel):
    """网关的总配置。"""

    model_config = ConfigDict(extra="forbid")

    server: ServerConfig = Field(default_factory=ServerConfig)
    auth: AuthConfig = Field(default_factory=AuthConfig)
    store: StoreConfig = Field(default_factory=StoreConfig)
    devices: dict[str, DeviceInstanceConfig] = Field(default_factory=dict)


class ConfigError(Exception):
    """配置文件找不到或内容不合法。"""


def load_config(path: str | Path | None = None) -> GatewayConfig:
    """读取并校验网关配置。

    Args:
        path: 配置文件路径；为 None 时先看环境变量 DEVICE_GATEWAY_CONFIG，再看默认路径。

    Returns:
        校验通过的配置。

    Raises:
        ConfigError: 找不到配置文件，或内容不合法。
    """
    if path is None:
        env_path = os.environ.get(CONFIG_PATH_ENV, "").strip()
        path = Path(env_path) if env_path else DEFAULT_CONFIG_PATH
    path = Path(path)
    if not path.is_file():
        raise ConfigError(f"找不到网关配置文件：{path}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"网关配置文件不是合法的 YAML：{path}：{exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"网关配置文件顶层必须是对象：{path}")
    try:
        return GatewayConfig.model_validate(raw)
    except ValidationError as exc:
        raise ConfigError(f"网关配置不合法（{path}）：{_format_error(exc)}") from exc


def _format_error(error: ValidationError) -> str:
    """把字段校验错误整理成一行说明。

    Args:
        error: Pydantic 的校验错误。

    Returns:
        形如"devices.raman_2278.package: Field required"的说明，多处错误用分号隔开。
    """
    parts = []
    for item in error.errors():
        location = ".".join(str(part) for part in item.get("loc", ())) or "(根)"
        parts.append(f"{location}: {item.get('msg', '')}")
    return "；".join(parts)
```

新建 `device-gateway/gateway/envelope.py`：

```python
"""统一包络与业务错误码，取值见 SLS-PR-01 第 2.3、2.4 节。"""

from datetime import datetime, timezone
from typing import Any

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

DEFAULT_ERROR_MESSAGE: dict[int, str] = {
    40001: "参数校验失败",
    40101: "设备认证失败",
    40301: "无权限调用设备接口",
    40401: "资源不存在",
    40901: "状态冲突",
    41001: "设备不支持该能力",
    41002: "设备忙",
    42001: "设备硬件或工艺异常",
    50001: "设备内部错误",
}


class ApiError(Exception):
    """按业务码返回的错误，由应用统一转成带 HTTP 状态码的包络。"""

    def __init__(self, message: str, *, code: int = 50001) -> None:
        """初始化接口错误。

        Args:
            message: 面向用户的中文说明。
            code: 标准业务码。
        """
        super().__init__(message)
        self.message = message
        self.code = code


def now_text() -> str:
    """返回当前带时区的 ISO 8601 时间。"""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ok(data: Any = None) -> dict:
    """包一层成功包络。

    Args:
        data: 放在包络 data 里的数据。

    Returns:
        标准成功包络。
    """
    return {"code": 0, "message": "ok", "data": data, "timestamp": now_text()}


def error_body(code: int, message: str = "") -> dict:
    """包一层失败包络。

    Args:
        code: 标准业务码。
        message: 中文说明；为空时取业务码对应的默认说明。

    Returns:
        标准失败包络。
    """
    return {
        "code": code,
        "message": message or DEFAULT_ERROR_MESSAGE.get(code, "设备返回错误"),
        "data": None,
        "timestamp": now_text(),
    }
```

新建 `device-gateway/gateway/errors.py`：

```python
"""设备包与网关之间约定的异常。"""


class DeviceError(Exception):
    """设备侧业务错误，对应业务码 42001。"""

    def __init__(self, message: str, *, code: str = "E-DEVICE-01") -> None:
        """初始化设备业务错误。

        Args:
            message: 中文说明。
            code: 设备侧错误码。
        """
        super().__init__(message)
        self.message = message
        self.code = code


class DeviceUnreachable(Exception):
    """设备接口不可达或超时，对应业务码 50001。"""

    def __init__(self, message: str) -> None:
        """初始化不可达错误。

        Args:
            message: 中文说明。
        """
        super().__init__(message)
        self.message = message


class TaskCanceled(Exception):
    """任务收到停止请求。"""
```

- [x] **Step 5: 运行测试，确认通过**

Run: `cd E:/github_project/SpecLabOS/device-gateway && conda run -n SpecLabOS python -m pytest -q tests/test_config.py tests/test_envelope.py`
Expected: `19 passed`。

- [x] **Step 6: 提交**

```bash
cd E:/github_project/SpecLabOS
git add device-gateway
git commit -m "新增设备网关骨架：配置加载与统一包络" -m "- 网关配置用 Pydantic 严格校验，出错时指出具体字段
- 统一包络，以及 SLS-PR-01 业务码到 HTTP 状态码的映射
- 设备包与网关之间约定的异常类型"
```

### Task 2: 设备包契约、加载与设备包模板

**Files:**
- Create: `device-gateway/gateway/device_base.py`
- Create: `device-gateway/gateway/loader.py`
- Create: `device-gateway/devices/__init__.py`
- Create: `device-gateway/devices/_template/__init__.py`
- Create: `device-gateway/devices/_template/device.yaml`
- Create: `device-gateway/devices/_template/device.py`
- Create: `device-gateway/devices/_template/simulator.py`
- Test: `device-gateway/tests/test_device_base.py`、`device-gateway/tests/test_loader.py`

**Interfaces:**
- Consumes: Task 1 的 `gateway.errors`。
- Produces:
  - `gateway.device_base`：`GATEWAY_CAPABILITIES: tuple[str, ...]`、`API_VERSION`（值是 `"1.0"`）、`DeviceProfile(device_type, vendor, model, category, description="")`、`DeviceInstance(device_id, package, name="", location="", display_order=None, sim=False, timeout_seconds=30.0, status_timeout_seconds=None, endpoints={})`、`TaskTypeSpec(task_type, name, params_schema, result_schema, description, run)`、`task_type(task_type, *, name, params_schema=None, result_schema=None, description="")`、`TaskContext(task_id, params, on_progress=None)`、`Device(instance, profile)`。
  - `TaskContext` 的成员：属性 `task_id`、`params`、`cancel_requested`；方法 `report(progress, step="")`、`sleep(seconds)`、`on_stop(callback)`、`raise_if_canceled()`、`request_cancel()`。
  - `Device` 的成员：属性 `instance`、`profile`、`device_id`；抽象方法 `get_status() -> dict`；方法 `get_info() -> dict`、`task_types() -> dict[str, TaskTypeSpec]`、`list_files(task) -> list[dict]`、`read_file(task, file_id) -> tuple[bytes, str]`。
  - `gateway.loader`：`DEFAULT_DEVICES_DIR`、`PackageSpec(name, profile, device_class)`、`LoadedDevice(device, profile, instance)`、`PackageError`、`load_package(package_dir: Path) -> PackageSpec`、`scan_packages(devices_dir: Path) -> dict[str, PackageSpec]`、`build_devices(config, devices_dir=DEFAULT_DEVICES_DIR) -> list[LoadedDevice]`。

- [x] **Step 1: 写设备包模板**

模板不被网关扫描加载（下划线开头的目录跳过），它有两个用途：给以后写设备包的人照着抄，以及给框架测试和标准一致性测试当参考实现。

新建 `device-gateway/devices/__init__.py`，内容只有一行文档字符串 `"""设备包目录，一台设备一个包。"""`。新建 `device-gateway/devices/_template/__init__.py`，内容只有一行文档字符串 `"""设备包模板。"""`。

新建 `device-gateway/devices/_template/device.yaml`：

```yaml
# 设备类型声明。复制本目录到 devices/<设备包名>/ 后按实际设备填写，包名用英文小写。
device_type: DemoSpectrometer
vendor: demo
model: Demo-1000
category: 示例设备
description: 设备包模板，演示瞬时任务、耗时任务、失败与结果文件的写法
```

新建 `device-gateway/devices/_template/simulator.py`：

```python
"""示例设备的模拟后端，不连任何硬件。"""

import itertools
import threading


class DemoSimulator:
    """示例设备的模拟实现。"""

    def __init__(self) -> None:
        """初始化模拟后端。"""
        self._lock = threading.Lock()
        self._counter = itertools.count(1)

    def measure(self, sample: str, scans: int) -> dict:
        """模拟一次测量。

        Args:
            sample: 样品名称。
            scans: 扫描次数。

        Returns:
            测量结果。
        """
        with self._lock:
            serial = next(self._counter)
        return {"sample": sample, "scans": scans, "serial": serial, "value": 42.5}
```

新建 `device-gateway/devices/_template/device.py`：

```python
"""设备包模板：复制本目录后按实际设备改写。

设备包只用两种导入：契约从 gateway.device_base 等模块导入，包内其它模块用相对导入。
"""

from gateway.device_base import (
    Device,
    DeviceInstance,
    DeviceProfile,
    TaskContext,
    task_type,
)
from gateway.envelope import now_text
from gateway.errors import DeviceError

from .simulator import DemoSimulator

MEASURE_SCHEMA = {
    "type": "object",
    "properties": {
        "sample": {"type": "string", "description": "样品名称"},
        "scans": {
            "type": "integer",
            "minimum": 1,
            "maximum": 100,
            "default": 10,
            "description": "扫描次数",
        },
    },
    "required": ["sample"],
}
LONG_RUN_SCHEMA = {
    "type": "object",
    "properties": {
        "seconds": {
            "type": "number",
            "minimum": 0.1,
            "maximum": 60,
            "default": 2,
            "description": "运行秒数",
        },
    },
}


class DemoDevice(Device):
    """示例设备：演示瞬时任务、耗时任务、失败与结果文件的写法。"""

    def __init__(self, instance: DeviceInstance, profile: DeviceProfile) -> None:
        """初始化示例设备。

        Args:
            instance: 这台设备的实例配置。
            profile: 设备类型声明。
        """
        super().__init__(instance, profile)
        self._client = DemoSimulator()

    def get_status(self) -> dict:
        """返回设备状态；示例设备总是空闲。"""
        return {
            "device_id": self.device_id,
            "status": "IDLE",
            "current_task_id": None,
            "error": None,
            "components": [],
            "updated_at": now_text(),
        }

    @task_type("measure", name="测量", params_schema=MEASURE_SCHEMA, description="瞬时任务：调一次设备就拿到结果")
    def measure(self, params: dict, task: TaskContext) -> dict:
        """测量一个样品。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            测量结果。
        """
        return self._client.measure(params["sample"], int(params.get("scans") or 10))

    @task_type("long_run", name="长时间运行", params_schema=LONG_RUN_SCHEMA, description="耗时任务：循环轮询，直到结束或被停止")
    def long_run(self, params: dict, task: TaskContext) -> dict:
        """运行一段时间，每一步上报进度；收到停止请求时 sleep 会抛 TaskCanceled。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            运行结果。
        """
        seconds = float(params.get("seconds") or 2)
        steps = 10
        for step in range(1, steps + 1):
            task.report(step * 100 // steps, f"第 {step} 步")
            task.sleep(seconds / steps)
        return {"done": True, "seconds": seconds}

    @task_type("fail", name="必然失败", description="演示设备侧业务错误如何上报")
    def fail(self, params: dict, task: TaskContext) -> dict:
        """演示失败：抛 DeviceError，任务记为失败并带上原因。"""
        raise DeviceError("示例故障：缺试剂")

    def list_files(self, task: dict) -> list[dict]:
        """测量任务带一个结果文件，其它任务没有文件。

        Args:
            task: 任务对象。

        Returns:
            文件对象列表。
        """
        if task.get("task_type") != "measure":
            return []
        return [
            {
                "file_id": "F-0001",
                "name": f"{task['task_id']}-result.csv",
                "format": "csv",
                "size": 32,
                "category": "report",
                "checksum": None,
                "created_at": task.get("ended_at") or now_text(),
            }
        ]

    def read_file(self, task: dict, file_id: str) -> tuple[bytes, str]:
        """读取结果文件。

        Args:
            task: 任务对象。
            file_id: 文件 ID。

        Returns:
            （文件字节，媒体类型）。

        Raises:
            KeyError: 文件不存在。
        """
        if file_id != "F-0001":
            raise KeyError(file_id)
        content = f"task,{task['task_id']}\nstatus,COMPLETED\n".encode("utf-8")
        return content, "text/csv"
```

- [x] **Step 2: 写失败的测试**

新建 `device-gateway/tests/test_device_base.py`：

```python
"""设备包契约测试：设备基类、任务上下文与任务类型声明。"""

import time

import pytest

from gateway.device_base import (
    GATEWAY_CAPABILITIES,
    Device,
    DeviceInstance,
    DeviceProfile,
    TaskContext,
    task_type,
)
from gateway.errors import TaskCanceled

PING_SCHEMA = {"type": "object", "properties": {"n": {"type": "integer"}}}
RESULT_SCHEMA = {"type": "object"}


def _sample_device_class():
    """构造一个最小的设备类，供契约测试使用。"""

    class SampleDevice(Device):
        """样例设备。"""

        def get_status(self) -> dict:
            """样例设备总是空闲。"""
            return {"status": "IDLE"}

        @task_type(
            "ping",
            name="连通测试",
            params_schema=PING_SCHEMA,
            result_schema=RESULT_SCHEMA,
            description="调一次设备",
        )
        def ping(self, params: dict, task: TaskContext) -> dict:
            """回显参数。"""
            return {"n": params.get("n", 0)}

    return SampleDevice


def _profile() -> DeviceProfile:
    """返回样例设备的类型声明。"""
    return DeviceProfile(
        device_type="Sample",
        vendor="sample",
        model="S-1",
        category="样例设备",
        description="样例",
    )


def test_task_types_are_collected_from_decorated_methods() -> None:
    """带 @task_type 的方法被登记成任务类型，并能通过它调到方法。"""
    device = _sample_device_class()(
        DeviceInstance(device_id="sample-01", package="sample"), _profile()
    )

    specs = device.task_types()

    assert list(specs) == ["ping"]
    assert specs["ping"].name == "连通测试"
    assert specs["ping"].params_schema == PING_SCHEMA
    assert specs["ping"].result_schema == RESULT_SCHEMA
    assert specs["ping"].run({"n": 3}, TaskContext("T-1", {"n": 3})) == {"n": 3}


def test_get_info_follows_the_standard() -> None:
    """设备信息带齐标准要求的字段，能力声明是网关固定的四个。"""
    device = _sample_device_class()(
        DeviceInstance(device_id="sample-01", package="sample"), _profile()
    )

    info = device.get_info()

    assert info["device_id"] == "sample-01"
    assert info["vendor"] == "sample"
    assert info["model"] == "S-1"
    assert info["serial_number"] == "unknown"
    assert info["firmware_version"] == "unknown"
    assert info["api_version"] == "1.0"
    assert info["capabilities"] == list(GATEWAY_CAPABILITIES)
    assert info["support_callback"] is False
    assert info["support_queue"] is False
    assert info["description"] == "样例"
    assert info["task_types"] == [
        {
            "task_type": "ping",
            "name": "连通测试",
            "params_schema": PING_SCHEMA,
            "result_schema": RESULT_SCHEMA,
            "description": "调一次设备",
        }
    ]


def test_duplicate_task_type_is_rejected() -> None:
    """同一种任务类型声明两次时，构造设备就报错。"""

    class BrokenDevice(Device):
        """重复声明的设备。"""

        def get_status(self) -> dict:
            """总是空闲。"""
            return {"status": "IDLE"}

        @task_type("ping", name="连通测试一")
        def ping_one(self, params: dict, task: TaskContext) -> dict:
            """第一个。"""
            return {}

        @task_type("ping", name="连通测试二")
        def ping_two(self, params: dict, task: TaskContext) -> dict:
            """第二个。"""
            return {}

    with pytest.raises(ValueError, match="重复声明了任务类型 ping"):
        BrokenDevice(DeviceInstance(device_id="broken", package="broken"), _profile())


def test_files_are_empty_by_default() -> None:
    """没实现文件方法的设备包，文件列表为空，读取时报文件不存在。"""
    device = _sample_device_class()(
        DeviceInstance(device_id="sample-01", package="sample"), _profile()
    )

    assert device.list_files({"task_type": "ping"}) == []
    with pytest.raises(KeyError):
        device.read_file({"task_type": "ping"}, "F-0001")


def test_sleep_raises_immediately_after_cancel() -> None:
    """收到停止请求后，sleep 立即抛 TaskCanceled，不再等满。"""
    context = TaskContext("T-1", {})
    context.request_cancel()
    started = time.monotonic()

    with pytest.raises(TaskCanceled):
        context.sleep(30)

    assert context.cancel_requested is True
    assert time.monotonic() - started < 1


def test_sleep_waits_when_not_canceled() -> None:
    """没有停止请求时 sleep 正常等待，不抛异常。"""
    context = TaskContext("T-1", {})
    started = time.monotonic()

    context.sleep(0.1)

    # 定时器有精度误差，留一点余量
    assert time.monotonic() - started >= 0.08


def test_report_clamps_and_forwards_progress() -> None:
    """上报的进度被限制在 0 到 100，并连同当前步骤交给回调。"""
    calls: list[tuple[int, str]] = []
    context = TaskContext("T-1", {}, on_progress=lambda progress, step: calls.append((progress, step)))

    context.report(150, "过半")
    context.report(-5)
    context.report(40, "采集")

    assert calls == [(100, "过半"), (0, ""), (40, "采集")]


def test_stop_callbacks_run_once() -> None:
    """停止函数只在第一次停止请求时被调用。"""
    calls: list[str] = []
    context = TaskContext("T-1", {})
    context.on_stop(lambda: calls.append("一"))
    context.on_stop(lambda: calls.append("二"))

    context.request_cancel()
    context.request_cancel()

    assert calls == ["一", "二"]


def test_stop_callback_registered_after_cancel_runs_at_once() -> None:
    """停止请求之后才登记的停止函数立即执行，不会漏掉。"""
    calls: list[str] = []
    context = TaskContext("T-1", {})
    context.request_cancel()

    context.on_stop(lambda: calls.append("迟到的"))

    assert calls == ["迟到的"]


def test_failing_stop_callback_does_not_block_others() -> None:
    """一个停止函数抛异常，不影响停止请求本身和其它停止函数。"""

    def boom() -> None:
        """故意失败。"""
        raise RuntimeError("厂商停止接口挂了")

    calls: list[str] = []
    context = TaskContext("T-1", {})
    context.on_stop(boom)
    context.on_stop(lambda: calls.append("二"))

    context.request_cancel()

    assert calls == ["二"]
    assert context.cancel_requested is True


def test_raise_if_canceled() -> None:
    """没收到停止请求时什么都不做，收到后抛 TaskCanceled。"""
    context = TaskContext("T-1", {})
    context.raise_if_canceled()
    context.request_cancel()

    with pytest.raises(TaskCanceled):
        context.raise_if_canceled()
```

新建 `device-gateway/tests/test_loader.py`：

```python
"""设备包加载测试。"""

import shutil
from pathlib import Path

import pytest

from gateway.config import load_config
from gateway.device_base import Device
from gateway.loader import PackageError, build_devices, load_package, scan_packages
from tests.support import TEMPLATE_DIR, write_config

PROFILE = "device_type: Demo\nvendor: demo\ncategory: 示例\n"
MINIMAL_DEVICE = '''
"""最小设备包。"""

from gateway.device_base import Device, TaskContext, task_type


class MinimalDevice(Device):
    """最小设备。"""

    def get_status(self) -> dict:
        """总是空闲。"""
        return {"status": "IDLE"}

    @task_type("ping", name="连通测试")
    def ping(self, params: dict, task: TaskContext) -> dict:
        """回显。"""
        return {"ok": True}
'''


def _write_package(
    devices_dir: Path,
    name: str,
    device_source: str,
    profile: str | None = PROFILE,
) -> Path:
    """在临时目录里写一个设备包。

    Args:
        devices_dir: 设备包根目录。
        name: 包名。
        device_source: device.py 的内容。
        profile: device.yaml 的内容，缺省是合法的声明。

    Returns:
        设备包目录。
    """
    package_dir = devices_dir / name
    package_dir.mkdir(parents=True)
    (package_dir / "__init__.py").write_text("", encoding="utf-8")
    if profile is not None:
        (package_dir / "device.yaml").write_text(profile, encoding="utf-8")
    (package_dir / "device.py").write_text(device_source, encoding="utf-8")
    return package_dir


def test_load_package_reads_profile_and_device_class(tmp_path: Path) -> None:
    """读出设备包的类型声明，并找到唯一的设备类。"""
    spec = load_package(TEMPLATE_DIR)

    assert spec.name == "_template"
    assert spec.profile.device_type == "DemoSpectrometer"
    assert spec.profile.vendor == "demo"
    assert spec.profile.category == "示例设备"
    assert issubclass(spec.device_class, Device)


def test_load_package_reports_missing_device_yaml(tmp_path: Path) -> None:
    """缺少 device.yaml 时报错。"""
    package_dir = _write_package(tmp_path / "devices", "demo", MINIMAL_DEVICE, profile=None)

    with pytest.raises(PackageError, match="demo 缺少 device.yaml"):
        load_package(package_dir)


def test_load_package_reports_missing_profile_fields(tmp_path: Path) -> None:
    """类型声明缺字段时报错，并指出缺的是哪个。"""
    package_dir = _write_package(tmp_path / "devices", "demo", MINIMAL_DEVICE, "device_type: Demo\n")

    with pytest.raises(PackageError, match="缺少字段：vendor, category"):
        load_package(package_dir)


def test_load_package_rejects_package_without_device_class(tmp_path: Path) -> None:
    """device.py 里没有 Device 的子类时报错。"""
    source = '"""没有设备类。"""\n\nVALUE = 1\n'
    package_dir = _write_package(tmp_path / "devices", "demo", source)

    with pytest.raises(PackageError, match="没有 Device 的子类"):
        load_package(package_dir)


def test_load_package_rejects_two_device_classes(tmp_path: Path) -> None:
    """device.py 里有两个 Device 的子类时报错，并列出类名。"""
    source = MINIMAL_DEVICE + (
        "\n\nclass AnotherDevice(Device):\n"
        '    """第二个。"""\n\n'
        "    def get_status(self) -> dict:\n"
        '        """总是空闲。"""\n'
        '        return {"status": "IDLE"}\n'
    )
    package_dir = _write_package(tmp_path / "devices", "demo", source)

    with pytest.raises(PackageError, match="有多个 Device 子类：AnotherDevice, MinimalDevice"):
        load_package(package_dir)


def test_load_package_reports_import_error(tmp_path: Path) -> None:
    """设备包里有导入错误时报错，带上原因。"""
    source = "import no_such_module_for_gateway_tests\n" + MINIMAL_DEVICE
    package_dir = _write_package(tmp_path / "devices", "demo", source)

    with pytest.raises(PackageError, match="导入失败"):
        load_package(package_dir)


def test_scan_packages_skips_underscore_dirs_and_isolates_bad_package(tmp_path: Path) -> None:
    """下划线开头的目录不加载；坏包被跳过，不影响同一目录里的好包。"""
    devices_dir = tmp_path / "devices"
    shutil.copytree(TEMPLATE_DIR, devices_dir / "demo")
    _write_package(devices_dir, "broken", "import no_such_module_for_gateway_tests\n")
    (devices_dir / "_hidden").mkdir()

    packages = scan_packages(devices_dir)

    assert list(packages) == ["demo"]


def test_build_devices_loads_enabled_instances_and_skips_failures(tmp_path: Path) -> None:
    """启用的实例被实例化，停用的不加载，包缺失的实例被跳过。"""
    devices_dir = tmp_path / "devices"
    shutil.copytree(TEMPLATE_DIR, devices_dir / "demo")
    config_file = write_config(
        tmp_path / "gateway.yaml",
        {
            "demo-01": {"package": "demo", "display_order": 3, "endpoints": {"address": "demo.local"}},
            "demo-02": {"package": "demo", "enabled": False},
            "ghost-01": {"package": "no-such-package"},
        },
    )
    config = load_config(config_file)

    loaded = build_devices(config, devices_dir)

    assert [item.device.device_id for item in loaded] == ["demo-01"]
    instance = loaded[0].instance
    assert instance.name == "demo-01"
    assert instance.display_order == 3
    assert instance.sim is False
    assert instance.timeout_seconds == 30.0
    assert instance.status_timeout_seconds is None
    assert instance.endpoints == {"address": "demo.local"}
    assert loaded[0].profile.device_type == "DemoSpectrometer"
```

- [x] **Step 3: 运行测试，确认失败**

Run: `cd E:/github_project/SpecLabOS/device-gateway && conda run -n SpecLabOS python -m pytest -q tests/test_device_base.py tests/test_loader.py`
Expected: FAIL，报 `ModuleNotFoundError: No module named 'gateway.device_base'`。

- [x] **Step 4: 实现设备包契约**

新建 `device-gateway/gateway/device_base.py`：

```python
"""设备包契约：设备基类、任务上下文与任务类型声明。"""

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from threading import Event
from typing import Any, Callable

from gateway.errors import TaskCanceled

logger = logging.getLogger(__name__)

# 网关对每台设备都实现的标准动作，见 SLS-PR-01 第 2.7 节
GATEWAY_CAPABILITIES: tuple[str, ...] = (
    "task.create",
    "task.stop",
    "task.start",
    "task.list",
)
API_VERSION = "1.0"


@dataclass(frozen=True)
class DeviceProfile:
    """设备类型声明，来自设备包的 device.yaml。"""

    device_type: str
    vendor: str
    model: str
    category: str
    description: str = ""


@dataclass(frozen=True)
class DeviceInstance:
    """一台设备实例的配置。"""

    device_id: str
    package: str
    name: str = ""
    location: str = ""
    display_order: int | None = None
    sim: bool = False
    timeout_seconds: float = 30.0
    status_timeout_seconds: float | None = None
    endpoints: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class TaskTypeDeclaration:
    """@task_type 装饰器记在方法上的声明。"""

    task_type: str
    name: str
    params_schema: dict
    result_schema: dict | None
    description: str


@dataclass(frozen=True)
class TaskTypeSpec:
    """一种任务类型及其执行入口。"""

    task_type: str
    name: str
    params_schema: dict
    result_schema: dict | None
    description: str
    run: Callable[[dict, "TaskContext"], Any]


def task_type(
    task_type: str,
    *,
    name: str,
    params_schema: dict | None = None,
    result_schema: dict | None = None,
    description: str = "",
) -> Callable:
    """把设备类的一个方法登记为一种任务类型。

    被装饰的方法形如 def run(self, params: dict, task: TaskContext) -> dict，
    返回值是任务结果的 data，抛 TaskCanceled 表示任务被停止。

    Args:
        task_type: 任务类型标识。
        name: 显示名。
        params_schema: 任务参数的 JSON Schema。
        result_schema: 结果 data 的 JSON Schema。
        description: 说明。

    Returns:
        装饰器。
    """
    declaration = TaskTypeDeclaration(
        task_type=task_type,
        name=name,
        params_schema=params_schema or {"type": "object"},
        result_schema=result_schema,
        description=description,
    )

    def decorator(fn: Callable) -> Callable:
        """把声明挂在方法上。

        Args:
            fn: 被装饰的方法。

        Returns:
            原方法。
        """
        fn.__task_type_declaration__ = declaration
        return fn

    return decorator


class TaskContext:
    """任务上下文：任务方法用它上报进度、等待和感知停止请求。"""

    def __init__(
        self,
        task_id: str,
        params: dict,
        on_progress: Callable[[int, str], None] | None = None,
    ) -> None:
        """初始化任务上下文。

        Args:
            task_id: 任务 ID。
            params: 任务参数。
            on_progress: 进度上报回调，入参是进度与当前步骤。
        """
        self._task_id = task_id
        self._params = params
        self._on_progress = on_progress
        self._cancel_event = Event()
        self._stop_callbacks: list[Callable[[], None]] = []

    @property
    def task_id(self) -> str:
        """任务 ID。"""
        return self._task_id

    @property
    def params(self) -> dict:
        """任务参数。"""
        return self._params

    @property
    def cancel_requested(self) -> bool:
        """是否收到过停止请求。"""
        return self._cancel_event.is_set()

    def report(self, progress: int, step: str = "") -> None:
        """上报进度与当前步骤。

        Args:
            progress: 进度百分比，超出 0 到 100 的部分会被截断。
            step: 当前步骤说明。
        """
        if self._on_progress is not None:
            self._on_progress(max(0, min(100, int(progress))), step)

    def sleep(self, seconds: float) -> None:
        """等待一段时间，收到停止请求时立即结束。

        Args:
            seconds: 等待秒数。

        Raises:
            TaskCanceled: 等待期间收到停止请求。
        """
        if self._cancel_event.wait(max(float(seconds), 0.0)):
            raise TaskCanceled("任务被停止")

    def on_stop(self, callback: Callable[[], None]) -> None:
        """登记收到停止请求时要调用的函数，例如厂商的停止接口。

        已经收到过停止请求时，这个函数立即执行。

        Args:
            callback: 无参函数。
        """
        if self._cancel_event.is_set():
            self._run_stop_callbacks([callback])
            return
        self._stop_callbacks.append(callback)

    def raise_if_canceled(self) -> None:
        """收到停止请求时抛出 TaskCanceled。

        Raises:
            TaskCanceled: 已收到停止请求。
        """
        if self._cancel_event.is_set():
            raise TaskCanceled("任务被停止")

    def request_cancel(self) -> None:
        """发出停止请求：置位，并调用已登记的停止函数。由任务管理器调用。"""
        self._cancel_event.set()
        callbacks = self._stop_callbacks
        self._stop_callbacks = []
        self._run_stop_callbacks(callbacks)

    @staticmethod
    def _run_stop_callbacks(callbacks: list[Callable[[], None]]) -> None:
        """依次执行停止函数，单个失败不影响其余。

        Args:
            callbacks: 停止函数列表。
        """
        for callback in callbacks:
            try:
                callback()
            except Exception:  # noqa: BLE001 - 停止函数失败不掩盖停止请求本身
                logger.warning("停止函数执行失败", exc_info=True)
```

接着在 `gateway/device_base.py` 末尾追加设备基类：

```python


class Device(ABC):
    """设备包基类。设备包在 devices/<包名>/device.py 里继承它，一种任务类型一个方法。"""

    def __init__(self, instance: DeviceInstance, profile: DeviceProfile) -> None:
        """初始化设备。

        Args:
            instance: 这台设备的实例配置。
            profile: 设备类型声明。
        """
        self.instance = instance
        self.profile = profile
        self._task_types = self._collect_task_types()

    @property
    def device_id(self) -> str:
        """设备标识。"""
        return self.instance.device_id

    @abstractmethod
    def get_status(self) -> dict:
        """返回标准 3.1 节的设备状态对象。

        设备接口不可达时抛 DeviceUnreachable，设备侧异常抛 DeviceError。

        Returns:
            至少含 status 的字典，status 取 IDLE、BUSY、MAINTENANCE、ERROR。
        """

    def get_info(self) -> dict:
        """返回标准 4.1 节的设备信息。

        Returns:
            含设备信息、能力声明与任务类型清单的字典。
        """
        return {
            "device_id": self.device_id,
            "vendor": self.profile.vendor,
            "model": self.profile.model,
            "serial_number": self.instance.endpoints.get("serial_number", "unknown"),
            "firmware_version": "unknown",
            "api_version": API_VERSION,
            "capabilities": list(GATEWAY_CAPABILITIES),
            "task_types": [
                self._public_task_type(spec) for spec in self._task_types.values()
            ],
            "support_callback": False,
            "support_queue": False,
            "description": self.profile.description,
        }

    def task_types(self) -> dict[str, TaskTypeSpec]:
        """返回任务类型表，键是任务类型标识。

        Returns:
            任务类型表。
        """
        return dict(self._task_types)

    def list_files(self, task: dict) -> list[dict]:
        """返回一个任务的结果文件清单；默认没有文件。

        Args:
            task: 任务对象。

        Returns:
            标准 4.7.1 节的文件对象列表。
        """
        return []

    def read_file(self, task: dict, file_id: str) -> tuple[bytes, str]:
        """读取一个结果文件的内容；默认没有文件。

        Args:
            task: 任务对象。
            file_id: 文件 ID。

        Returns:
            （文件字节，媒体类型）。

        Raises:
            KeyError: 文件不存在。
        """
        raise KeyError(file_id)

    @staticmethod
    def _public_task_type(spec: TaskTypeSpec) -> dict:
        """把任务类型整理成设备信息里的条目。

        Args:
            spec: 任务类型。

        Returns:
            含 task_type、name、params_schema 的字典，有结果定义时带上 result_schema。
        """
        item = {
            "task_type": spec.task_type,
            "name": spec.name,
            "params_schema": spec.params_schema,
            "description": spec.description,
        }
        if spec.result_schema is not None:
            item["result_schema"] = spec.result_schema
        return item

    def _collect_task_types(self) -> dict[str, TaskTypeSpec]:
        """收集本设备用 @task_type 登记的任务类型。

        Returns:
            任务类型表。

        Raises:
            ValueError: 同一种任务类型被声明了两次。
        """
        specs: dict[str, TaskTypeSpec] = {}
        for attr_name in dir(type(self)):
            attribute = getattr(type(self), attr_name)
            declaration = getattr(attribute, "__task_type_declaration__", None)
            if declaration is None:
                continue
            if declaration.task_type in specs:
                raise ValueError(f"设备包重复声明了任务类型 {declaration.task_type}")
            specs[declaration.task_type] = TaskTypeSpec(
                task_type=declaration.task_type,
                name=declaration.name,
                params_schema=declaration.params_schema,
                result_schema=declaration.result_schema,
                description=declaration.description,
                run=getattr(self, attr_name),
            )
        return specs
```

- [x] **Step 5: 实现设备包加载**

新建 `device-gateway/gateway/loader.py`：

```python
"""扫描并实例化设备包。"""

import importlib
import importlib.util
import inspect
import logging
import sys
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

import yaml

from gateway.config import GatewayConfig
from gateway.device_base import Device, DeviceInstance, DeviceProfile

logger = logging.getLogger(__name__)

DEFAULT_DEVICES_DIR = Path(__file__).resolve().parent.parent / "devices"
# 设备包按这个前缀导入，避免与网关自身、测试目录里的同名包冲突
_MODULE_PREFIX = "device_packages"
_REQUIRED_PROFILE_FIELDS = ("device_type", "vendor", "category")


@dataclass(frozen=True)
class PackageSpec:
    """一个设备包：类型声明与设备类。"""

    name: str
    profile: DeviceProfile
    device_class: type[Device]


@dataclass(frozen=True)
class LoadedDevice:
    """加载好的一台设备实例。"""

    device: Device
    profile: DeviceProfile
    instance: DeviceInstance


class PackageError(Exception):
    """设备包不合法，或加载失败。"""


def load_package(package_dir: Path) -> PackageSpec:
    """加载一个设备包。

    Args:
        package_dir: 设备包目录，里面有 device.yaml、__init__.py 和 device.py。

    Returns:
        设备包的类型声明与设备类。

    Raises:
        PackageError: 缺文件、声明不合法、导入失败，或设备类不是恰好一个。
    """
    package_dir = Path(package_dir)
    name = package_dir.name
    profile = _load_profile(package_dir)
    module = _import_device_module(package_dir)
    return PackageSpec(
        name=name,
        profile=profile,
        device_class=_find_device_class(module, name),
    )


def scan_packages(devices_dir: Path) -> dict[str, PackageSpec]:
    """扫描设备包目录，下划线和点开头的目录不加载。

    一个包加载失败只跳过它，并记错误日志。

    Args:
        devices_dir: 设备包根目录。

    Returns:
        包名到设备包的映射，按包名排序。
    """
    packages: dict[str, PackageSpec] = {}
    if not devices_dir.is_dir():
        return packages
    for path in sorted(devices_dir.iterdir()):
        if not path.is_dir() or path.name.startswith(("_", ".")):
            continue
        try:
            packages[path.name] = load_package(path)
        except PackageError as exc:
            logger.error("设备包 %s 加载失败，已跳过：%s", path.name, exc)
    return packages


def build_devices(
    config: GatewayConfig,
    devices_dir: Path = DEFAULT_DEVICES_DIR,
) -> list[LoadedDevice]:
    """按配置实例化设备。

    停用的实例不加载；包不存在或实例化失败的实例被跳过，不影响其它设备。

    Args:
        config: 网关配置。
        devices_dir: 设备包根目录。

    Returns:
        加载好的设备实例列表，顺序同配置。
    """
    packages = scan_packages(Path(devices_dir))
    loaded: list[LoadedDevice] = []
    for device_id, instance_config in config.devices.items():
        if not instance_config.enabled:
            continue
        package = packages.get(instance_config.package)
        if package is None:
            logger.error(
                "设备 %s 用的设备包 %s 不存在或加载失败，已跳过",
                device_id,
                instance_config.package,
            )
            continue
        instance = DeviceInstance(
            device_id=device_id,
            package=instance_config.package,
            name=instance_config.name or device_id,
            location=instance_config.location,
            display_order=instance_config.display_order,
            sim=instance_config.sim,
            timeout_seconds=instance_config.timeout_seconds,
            status_timeout_seconds=instance_config.status_timeout_seconds,
            endpoints=dict(instance_config.endpoints),
        )
        try:
            device = package.device_class(instance, package.profile)
        except Exception:  # noqa: BLE001 - 设备包构造失败只影响它自己
            logger.exception("设备 %s 实例化失败，已跳过", device_id)
            continue
        loaded.append(
            LoadedDevice(device=device, profile=package.profile, instance=instance)
        )
    return loaded


def _load_profile(package_dir: Path) -> DeviceProfile:
    """读取并校验设备包的类型声明。

    Args:
        package_dir: 设备包目录。

    Returns:
        类型声明。

    Raises:
        PackageError: 缺少 device.yaml、内容不是对象或缺少必填字段。
    """
    name = package_dir.name
    config_file = package_dir / "device.yaml"
    if not config_file.is_file():
        raise PackageError(f"设备包 {name} 缺少 device.yaml")
    try:
        raw = yaml.safe_load(config_file.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise PackageError(f"设备包 {name} 的 device.yaml 不是合法的 YAML：{exc}") from exc
    if not isinstance(raw, dict):
        raise PackageError(f"设备包 {name} 的 device.yaml 顶层必须是对象")
    missing = [
        field_name
        for field_name in _REQUIRED_PROFILE_FIELDS
        if not str(raw.get(field_name) or "").strip()
    ]
    if missing:
        raise PackageError(f"设备包 {name} 的 device.yaml 缺少字段：{', '.join(missing)}")
    device_type = str(raw["device_type"]).strip()
    return DeviceProfile(
        device_type=device_type,
        vendor=str(raw["vendor"]).strip(),
        model=str(raw.get("model") or device_type).strip(),
        category=str(raw["category"]).strip(),
        description=str(raw.get("description") or "").strip(),
    )


def _import_device_module(package_dir: Path) -> ModuleType:
    """把设备包目录当成 Python 包，导入它的 device 模块。

    每次都重新导入，因为测试里会复制出内容不同的同名包。

    Args:
        package_dir: 设备包目录。

    Returns:
        device 模块。

    Raises:
        PackageError: 缺少 __init__.py，或导入时出错。
    """
    name = package_dir.name
    module_name = f"{_MODULE_PREFIX}.{name}"
    _forget_modules(module_name)
    init_file = package_dir / "__init__.py"
    if not init_file.is_file():
        raise PackageError(f"设备包 {name} 缺少 __init__.py")
    spec = importlib.util.spec_from_file_location(
        module_name,
        init_file,
        submodule_search_locations=[str(package_dir)],
    )
    if spec is None or spec.loader is None:
        raise PackageError(f"设备包 {name} 无法作为 Python 包导入")
    package_module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = package_module
    try:
        spec.loader.exec_module(package_module)
        return importlib.import_module(f"{module_name}.device")
    except Exception as exc:  # noqa: BLE001 - 设备包里的任何导入错误都按包不合法处理
        _forget_modules(module_name)
        raise PackageError(f"设备包 {name} 导入失败：{exc}") from exc


def _find_device_class(module: ModuleType, name: str) -> type[Device]:
    """在 device 模块里找出唯一一个定义在该模块里的设备类。

    Args:
        module: device 模块。
        name: 包名，用于错误说明。

    Returns:
        设备类。

    Raises:
        PackageError: 没有设备类，或设备类不止一个。
    """
    classes = [
        cls
        for _, cls in inspect.getmembers(module, inspect.isclass)
        if issubclass(cls, Device)
        and cls is not Device
        and cls.__module__ == module.__name__
    ]
    if not classes:
        raise PackageError(f"设备包 {name} 的 device.py 里没有 Device 的子类")
    if len(classes) > 1:
        names = ", ".join(sorted(cls.__name__ for cls in classes))
        raise PackageError(f"设备包 {name} 的 device.py 里有多个 Device 子类：{names}")
    return classes[0]


def _forget_modules(module_name: str) -> None:
    """清掉模块缓存里指定包及其子模块。

    Args:
        module_name: 包的模块名。
    """
    prefix = f"{module_name}."
    for cached in [
        key for key in sys.modules if key == module_name or key.startswith(prefix)
    ]:
        sys.modules.pop(cached, None)
```

- [x] **Step 6: 运行测试，确认通过**

Run: `cd E:/github_project/SpecLabOS/device-gateway && conda run -n SpecLabOS python -m pytest -q`
Expected: `38 passed`（Task 1 的 19 个加本任务的 19 个）。

- [x] **Step 7: 提交**

```bash
cd E:/github_project/SpecLabOS
git add device-gateway
git commit -m "新增设备包契约、加载器与设备包模板" -m "- 设备基类与 @task_type：一种任务类型一个方法，瞬时与耗时任务写法一致
- 任务上下文提供进度上报、可被打断的等待与停止回调
- 扫描设备包目录并实例化，坏包只影响自己；模板包演示全部写法"
```

### Task 3: 任务账本与任务管理器

**Files:**
- Create: `device-gateway/gateway/store.py`
- Create: `device-gateway/gateway/tasks.py`
- Test: `device-gateway/tests/test_tasks.py`

**Interfaces:**
- Consumes: Task 2 的 `Device`、`DeviceInstance`、`TaskContext`、`TaskTypeSpec`、`load_package`。
- Produces:
  - `gateway.store`：`TaskStore(path: str)`，方法 `insert(record: dict)`、`update(task_id: str, **fields)`、`get(task_id: str) -> dict | None`、`find_by_client_task_id(device_id: str, client_task_id: str) -> dict | None`、`list_tasks(device_id, *, status=None, task_type=None, page=1, page_size=20) -> tuple[list[dict], int]`、`unfinished_tasks() -> list[dict]`、`delete_finished_before(cutoff: str) -> int`、`close()`。
  - 账本记录的键：`task_id`、`device_id`、`client_task_id`、`task_type`、`status`、`progress`、`step`、`params`、`error`、`result`、`result_ready`、`created_at`、`started_at`、`ended_at`。
  - `gateway.tasks`：`TERMINAL_STATES`、`RESTART_ERROR`、`CANCELED_ERROR`、`TaskError(message: str, *, code: int)`、`public_task(record: dict) -> dict`、`TaskManager(store: TaskStore)`。
  - `TaskManager` 的方法：`create_task(device, payload: dict) -> dict`、`start_task(device, task_id) -> dict`、`stop_task(device, task_id) -> dict`、`get_task(device, task_id) -> dict`、`list_tasks(device, *, status=None, task_type=None, page=1, page_size=20) -> tuple[list[dict], int]`、`get_results(device, task_id) -> dict`、`list_files(device, task_id) -> list[dict]`、`recover_after_restart() -> int`、`cleanup(retention_days: int) -> int`、`current_task_id(device_id) -> str | None`、`shutdown(wait_seconds=5.0)`。
  - 接口层把 `TaskError` 转成 `ApiError(exc.message, code=exc.code)`。

- [x] **Step 1: 写失败的测试**

新建 `device-gateway/tests/test_tasks.py`：

```python
"""任务账本与任务管理器测试。"""

import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from gateway.device_base import DeviceInstance, TaskContext, task_type
from gateway.envelope import now_text
from gateway.loader import load_package
from gateway.store import TaskStore
from gateway.tasks import CANCELED_ERROR, RESTART_ERROR, TaskError, TaskManager
from tests.support import TEMPLATE_DIR

TERMINAL = ("COMPLETED", "FAILED", "CANCELED")
HOOK_CALLS: list[str] = []


def _load_demo():
    """返回设备包模板的类型声明和设备类。"""
    spec = load_package(TEMPLATE_DIR)
    return spec.profile, spec.device_class


def _demo_device(device_id: str = "demo-01"):
    """用设备包模板构造一台示例设备。"""
    profile, device_class = _load_demo()
    return device_class(DeviceInstance(device_id=device_id, package="demo"), profile)


def _wait_until(predicate, timeout: float = 5.0) -> None:
    """轮询到条件成立，超时则失败。

    Args:
        predicate: 条件。
        timeout: 最长等待秒数。
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError("等待条件成立超时")


def _wait_terminal(manager: TaskManager, device, task_id: str) -> dict:
    """等任务进入终态并返回任务对象。"""
    _wait_until(lambda: manager.get_task(device, task_id)["status"] in TERMINAL)
    return manager.get_task(device, task_id)


@pytest.fixture
def setup():
    """提供一台示例设备和一个用内存账本的任务管理器。"""
    device = _demo_device()
    manager = TaskManager(TaskStore(":memory:"))
    yield device, manager
    manager.shutdown(wait_seconds=0)


def _try_create(setup, index: int):
    """尝试创建一个耗时任务，返回任务对象或抛出的 TaskError。

    Args:
        setup: 夹具返回的（设备，任务管理器）。
        index: 线程序号，未使用。
    """
    device, manager = setup
    try:
        return manager.create_task(
            device, {"task_type": "long_run", "params": {"seconds": 1}, "auto_start": True}
        )
    except TaskError as exc:
        return exc


def test_short_task_runs_to_completion(setup) -> None:
    """瞬时任务创建后进入执行，很快完成并带上结果。"""
    device, manager = setup

    created = manager.create_task(
        device,
        {"task_type": "measure", "params": {"sample": "S-001"}, "auto_start": True},
    )

    assert created["status"] in ("RUNNING", "COMPLETED")
    assert created["task_id"].startswith("T-") and len(created["task_id"]) == 14
    assert created["params"] == {"sample": "S-001"}
    assert created["client_task_id"] is None
    assert created["started_at"]
    final = _wait_terminal(manager, device, created["task_id"])
    assert final["status"] == "COMPLETED"
    assert final["progress"] == 100
    assert final["step"] == ""
    assert final["result_ready"] is True
    assert final["error"] is None
    assert final["ended_at"]
    assert manager.get_results(device, created["task_id"])["data"] == {
        "sample": "S-001",
        "scans": 10,
        "serial": 1,
        "value": 42.5,
    }
    assert manager.current_task_id("demo-01") is None


def test_task_without_auto_start_waits_for_start(setup) -> None:
    """不自动启动的任务停在 CREATED，启动后执行；已结束后再启动返回 40901。"""
    device, manager = setup

    created = manager.create_task(device, {"task_type": "measure", "params": {"sample": "S-002"}})

    assert created["status"] == "CREATED"
    assert created["started_at"] is None
    assert manager.start_task(device, created["task_id"])["status"] == "RUNNING"
    assert _wait_terminal(manager, device, created["task_id"])["status"] == "COMPLETED"
    with pytest.raises(TaskError) as exc_info:
        manager.start_task(device, created["task_id"])
    assert exc_info.value.code == 40901


def test_unknown_task_type_is_rejected(setup) -> None:
    """任务类型不在设备的任务类型清单里时返回 40001。"""
    device, manager = setup

    with pytest.raises(TaskError) as exc_info:
        manager.create_task(device, {"task_type": "no-such", "auto_start": True})

    assert exc_info.value.code == 40001
    assert exc_info.value.message == "不支持的任务类型：no-such"


def test_missing_required_param_is_rejected_in_chinese(setup) -> None:
    """缺必填参数时返回 40001，说明是中文并点出参数名。"""
    device, manager = setup

    with pytest.raises(TaskError) as exc_info:
        manager.create_task(device, {"task_type": "measure", "params": {}})

    assert exc_info.value.code == 40001
    assert exc_info.value.message == "任务参数不合法：缺少必填参数 sample"


def test_param_type_mismatch_is_rejected(setup) -> None:
    """参数类型不符合定义时返回 40001。"""
    device, manager = setup

    with pytest.raises(TaskError) as exc_info:
        manager.create_task(
            device, {"task_type": "measure", "params": {"sample": "S", "scans": "many"}}
        )

    assert exc_info.value.code == 40001
    assert "scans" in exc_info.value.message


def test_same_client_task_id_returns_existing_task(setup) -> None:
    """同一幂等键重复提交时返回已有任务，不新建。"""
    device, manager = setup
    payload = {"task_type": "measure", "params": {"sample": "S-003"}, "auto_start": True}

    first = manager.create_task(device, {**payload, "client_task_id": "run-1:step-1"})
    _wait_terminal(manager, device, first["task_id"])
    second = manager.create_task(
        device,
        {**payload, "params": {"sample": "S-004"}, "client_task_id": "run-1:step-1"},
    )

    assert second["task_id"] == first["task_id"]
    assert second["params"] == {"sample": "S-003"}
    assert manager.list_tasks(device)[1] == 1


def test_busy_device_rejects_create_and_start(setup) -> None:
    """设备有任务在执行时，创建任务和启动任务都返回 41002。"""
    device, manager = setup
    waiting = manager.create_task(device, {"task_type": "measure", "params": {"sample": "S-005"}})
    running = manager.create_task(
        device, {"task_type": "long_run", "params": {"seconds": 1}, "auto_start": True}
    )

    with pytest.raises(TaskError) as exc_info:
        manager.create_task(device, {"task_type": "measure", "params": {"sample": "S-006"}})
    assert exc_info.value.code == 41002
    assert running["task_id"] in exc_info.value.message
    with pytest.raises(TaskError) as exc_info:
        manager.start_task(device, waiting["task_id"])
    assert exc_info.value.code == 41002
    assert manager.current_task_id("demo-01") == running["task_id"]


def test_concurrent_create_leaves_single_running_task(setup) -> None:
    """八个线程同时创建任务：只有一个成功，其余都是 41002，账本里只有一条。"""
    device, manager = setup

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda index: _try_create(setup, index), range(8)))

    created = [item for item in results if not isinstance(item, TaskError)]
    rejected = [item for item in results if isinstance(item, TaskError)]
    assert len(created) == 1
    assert len(rejected) == 7
    assert all(item.code == 41002 for item in rejected)
    assert manager.list_tasks(device)[1] == 1


def test_stop_created_task_cancels_at_once(setup) -> None:
    """停止还没启动的任务立即变成 CANCELED；再停止返回 40901。"""
    device, manager = setup
    created = manager.create_task(device, {"task_type": "measure", "params": {"sample": "S-007"}})

    stopped = manager.stop_task(device, created["task_id"])

    assert stopped["status"] == "CANCELED"
    assert stopped["error"] == CANCELED_ERROR
    with pytest.raises(TaskError) as exc_info:
        manager.stop_task(device, created["task_id"])
    assert exc_info.value.code == 40901


def test_stop_running_task_returns_fast_and_ends_canceled(setup) -> None:
    """停止执行中的任务：接口很快返回，任务最终是 CANCELED，设备随后能接新任务。"""
    device, manager = setup
    running = manager.create_task(
        device, {"task_type": "long_run", "params": {"seconds": 5}, "auto_start": True}
    )
    _wait_until(lambda: manager.get_task(device, running["task_id"])["progress"] > 0)

    started = time.monotonic()
    stopped = manager.stop_task(device, running["task_id"])

    assert time.monotonic() - started < 3
    assert stopped["task_id"] == running["task_id"]
    final = _wait_terminal(manager, device, running["task_id"])
    assert final["status"] == "CANCELED"
    assert final["error"] == CANCELED_ERROR
    assert manager.current_task_id("demo-01") is None
    following = manager.create_task(
        device, {"task_type": "measure", "params": {"sample": "after"}, "auto_start": True}
    )
    assert _wait_terminal(manager, device, following["task_id"])["status"] == "COMPLETED"


def test_stop_hook_registered_by_task_is_called() -> None:
    """任务用 on_stop 登记的停止函数，在停止请求到来时被调用。"""
    HOOK_CALLS.clear()
    profile, device_class = _load_demo()

    class HookDevice(device_class):
        """带停止钩子的示例设备。"""

        @task_type("hooked_run", name="带停止钩子的耗时任务")
        def hooked_run(self, params: dict, task: TaskContext) -> dict:
            """登记停止函数后长跑。"""
            task.on_stop(lambda: HOOK_CALLS.append(task.task_id))
            task.report(10, "运行中")
            for _ in range(100):
                task.sleep(0.05)
            return {"done": True}

    device = HookDevice(DeviceInstance(device_id="demo-hook", package="demo"), profile)
    manager = TaskManager(TaskStore(":memory:"))
    running = manager.create_task(device, {"task_type": "hooked_run", "auto_start": True})
    _wait_until(lambda: manager.get_task(device, running["task_id"])["progress"] > 0)

    manager.stop_task(device, running["task_id"])

    assert HOOK_CALLS == [running["task_id"]]
    assert _wait_terminal(manager, device, running["task_id"])["status"] == "CANCELED"
    manager.shutdown()


def test_failed_task_carries_device_error(setup) -> None:
    """设备包抛 DeviceError 时任务记为失败并带上原因，结果接口能返回状态。"""
    device, manager = setup
    created = manager.create_task(device, {"task_type": "fail", "auto_start": True})

    final = _wait_terminal(manager, device, created["task_id"])

    assert final["status"] == "FAILED"
    assert final["error"] == {"code": "E-DEVICE-01", "message": "示例故障：缺试剂"}
    results = manager.get_results(device, created["task_id"])
    assert results["status"] == "FAILED"
    assert results["data"] == {}


def test_results_are_not_ready_before_completion(setup) -> None:
    """任务还没结束时取结果返回 40901。"""
    device, manager = setup
    created = manager.create_task(
        device, {"task_type": "long_run", "params": {"seconds": 1}, "auto_start": True}
    )

    with pytest.raises(TaskError) as exc_info:
        manager.get_results(device, created["task_id"])

    assert exc_info.value.code == 40901


def test_get_task_of_other_device_is_not_found(setup) -> None:
    """用另一台设备查这个任务时返回 40401。"""
    device, manager = setup
    created = manager.create_task(
        device, {"task_type": "measure", "params": {"sample": "S-008"}, "auto_start": True}
    )
    _wait_terminal(manager, device, created["task_id"])

    with pytest.raises(TaskError) as exc_info:
        manager.get_task(_demo_device("demo-02"), created["task_id"])

    assert exc_info.value.code == 40401
```

接着在 `device-gateway/tests/test_tasks.py` 末尾追加：

```python


def test_list_tasks_filters_and_paginates(setup) -> None:
    """任务列表最新的在前，可按状态与任务类型过滤，并分页。"""
    device, manager = setup
    for index in range(3):
        created = manager.create_task(
            device,
            {"task_type": "measure", "params": {"sample": f"S-01{index}"}, "auto_start": True},
        )
        _wait_terminal(manager, device, created["task_id"])
    running = manager.create_task(
        device, {"task_type": "long_run", "params": {"seconds": 1}, "auto_start": True}
    )

    items, total = manager.list_tasks(device)
    assert total == 4
    assert items[0]["task_id"] == running["task_id"]
    assert items[0]["status"] == "RUNNING"
    finished, total = manager.list_tasks(device, status="COMPLETED")
    assert total == 3
    assert [item["task_type"] for item in finished] == ["measure"] * 3
    page, total = manager.list_tasks(device, page=2, page_size=2)
    assert total == 4
    assert len(page) == 2
    long_runs, total = manager.list_tasks(device, task_type="long_run")
    assert total == 1
    assert "result" not in long_runs[0]
    assert "device_id" not in long_runs[0]


def _stored_task(task_id: str, status: str, *, ended_at: str | None) -> dict:
    """构造一条直接写进账本的任务记录。

    Args:
        task_id: 任务 ID。
        status: 状态。
        ended_at: 结束时间，未结束时为 None。

    Returns:
        账本记录。
    """
    return {
        "task_id": task_id,
        "device_id": "demo-01",
        "client_task_id": None,
        "task_type": "measure",
        "status": status,
        "params": {"sample": "old"},
        "created_at": "2020-01-01T00:00:00+00:00",
        "started_at": "2020-01-01T00:00:01+00:00" if status != "CREATED" else None,
        "ended_at": ended_at,
    }


def test_recover_after_restart_marks_unfinished_failed(tmp_path: Path) -> None:
    """重启后，上次没结束的任务标为失败并注明原因；已结束的不动，设备能接新任务。"""
    store_path = str(tmp_path / "gateway.sqlite3")
    store = TaskStore(store_path)
    store.insert(_stored_task("T-OLD00000001", "CREATED", ended_at=None))
    store.insert(_stored_task("T-OLD00000002", "RUNNING", ended_at=None))
    store.insert(_stored_task("T-OLD00000003", "COMPLETED", ended_at="2020-01-01T00:01:00+00:00"))
    store.close()
    device = _demo_device()
    manager = TaskManager(TaskStore(store_path))

    assert manager.recover_after_restart() == 2
    for task_id in ("T-OLD00000001", "T-OLD00000002"):
        record = manager.get_task(device, task_id)
        assert record["status"] == "FAILED"
        assert record["error"] == RESTART_ERROR
        assert record["result_ready"] is True
        assert record["ended_at"]
    assert manager.get_task(device, "T-OLD00000003")["status"] == "COMPLETED"
    assert manager.recover_after_restart() == 0
    following = manager.create_task(
        device, {"task_type": "measure", "params": {"sample": "after-restart"}, "auto_start": True}
    )
    assert _wait_terminal(manager, device, following["task_id"])["status"] == "COMPLETED"
    manager.shutdown()


def test_cleanup_deletes_only_old_finished_tasks() -> None:
    """到期清理只删超过保留天数的已结束任务，未结束的和最近的不动。"""
    store = TaskStore(":memory:")
    old = "2020-01-01T00:00:00+00:00"
    store.insert({**_stored_task("T-OLD00000001", "COMPLETED", ended_at=old), "result_ready": True})
    store.insert(_stored_task("T-OLD00000002", "CREATED", ended_at=None))
    store.insert(
        {**_stored_task("T-NEW00000003", "COMPLETED", ended_at=now_text()), "result_ready": True}
    )
    manager = TaskManager(store)

    assert manager.cleanup(7) == 1

    assert store.get("T-OLD00000001") is None
    assert store.get("T-OLD00000002") is not None
    assert store.get("T-NEW00000003") is not None
```

- [x] **Step 2: 运行测试，确认失败**

Run: `cd E:/github_project/SpecLabOS/device-gateway && conda run -n SpecLabOS python -m pytest -q tests/test_tasks.py`
Expected: FAIL，报 `ModuleNotFoundError: No module named 'gateway.store'`。

- [x] **Step 3: 实现任务账本**

新建 `device-gateway/gateway/store.py`：

```python
"""任务账本：SQLite 里的一张 tasks 表。"""

import json
import sqlite3
import threading
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY,
    device_id TEXT NOT NULL,
    client_task_id TEXT,
    task_type TEXT NOT NULL,
    status TEXT NOT NULL,
    progress INTEGER NOT NULL DEFAULT 0,
    step TEXT NOT NULL DEFAULT '',
    params TEXT NOT NULL,
    error TEXT,
    result TEXT,
    result_ready INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    started_at TEXT,
    ended_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_tasks_device_client
    ON tasks (device_id, client_task_id) WHERE client_task_id IS NOT NULL;
"""

_INSERT_SQL = (
    "INSERT INTO tasks (task_id, device_id, client_task_id, task_type, status, progress,"
    " step, params, error, result, result_ready, created_at, started_at, ended_at)"
    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
)
_TERMINAL_STATUSES = ("COMPLETED", "FAILED", "CANCELED")
# 可以用 update 写入的三类列
_JSON_COLUMNS = ("params", "error", "result")
_TEXT_COLUMNS = (
    "status",
    "step",
    "client_task_id",
    "created_at",
    "started_at",
    "ended_at",
)
_INT_COLUMNS = ("progress", "result_ready")


class TaskStore:
    """任务账本。同一个连接被多个线程共用，操作串行化。"""

    def __init__(self, path: str) -> None:
        """打开账本，表不存在时建表。

        Args:
            path: SQLite 文件路径；":memory:" 表示只用内存。
        """
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(_SCHEMA)
            self._conn.commit()

    @staticmethod
    def _dump(value: Any) -> str:
        """把对象存成 JSON 文本。

        Args:
            value: 对象。

        Returns:
            JSON 文本。
        """
        return json.dumps(value, ensure_ascii=False, default=str)

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> dict[str, Any]:
        """把一行整理成任务记录，JSON 列还原成对象。

        Args:
            row: 查询结果的一行。

        Returns:
            任务记录。
        """
        record = dict(row)
        record["params"] = json.loads(record["params"] or "{}")
        record["error"] = json.loads(record["error"]) if record["error"] else None
        record["result"] = json.loads(record["result"]) if record["result"] else None
        record["result_ready"] = bool(record["result_ready"])
        return record

    def insert(self, record: dict[str, Any]) -> None:
        """写入一条任务记录。

        Args:
            record: 任务记录，至少含 task_id、device_id、task_type、status、params、created_at。
        """
        with self._lock:
            self._conn.execute(
                _INSERT_SQL,
                (
                    record["task_id"],
                    record["device_id"],
                    record.get("client_task_id"),
                    record["task_type"],
                    record["status"],
                    int(record.get("progress") or 0),
                    record.get("step") or "",
                    self._dump(record.get("params") or {}),
                    self._dump(record["error"]) if record.get("error") else None,
                    self._dump(record["result"]) if record.get("result") is not None else None,
                    1 if record.get("result_ready") else 0,
                    record["created_at"],
                    record.get("started_at"),
                    record.get("ended_at"),
                ),
            )
            self._conn.commit()

    def update(self, task_id: str, **fields: Any) -> None:
        """更新一条任务记录的部分列。

        Args:
            task_id: 任务 ID。

        Raises:
            ValueError: 出现了不允许更新的列。
        """
        if not fields:
            return
        assignments = []
        values: list[Any] = []
        for column, value in fields.items():
            if column in _JSON_COLUMNS:
                assignments.append(f"{column} = ?")
                values.append(self._dump(value) if value is not None else None)
            elif column in _TEXT_COLUMNS:
                assignments.append(f"{column} = ?")
                values.append(None if value is None else str(value))
            elif column in _INT_COLUMNS:
                assignments.append(f"{column} = ?")
                values.append(int(bool(value)) if column == "result_ready" else int(value))
            else:
                raise ValueError(f"任务账本不支持更新列 {column}")
        values.append(task_id)
        with self._lock:
            self._conn.execute(
                f"UPDATE tasks SET {', '.join(assignments)} WHERE task_id = ?",
                values,
            )
            self._conn.commit()

    def get(self, task_id: str) -> dict[str, Any] | None:
        """按任务 ID 取记录。

        Args:
            task_id: 任务 ID。

        Returns:
            任务记录；不存在时为 None。
        """
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
        return self._row_to_record(row) if row is not None else None

    def find_by_client_task_id(
        self, device_id: str, client_task_id: str
    ) -> dict[str, Any] | None:
        """按幂等键取记录。

        Args:
            device_id: 设备标识。
            client_task_id: 幂等键。

        Returns:
            任务记录；不存在时为 None。
        """
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM tasks WHERE device_id = ? AND client_task_id = ?",
                (device_id, client_task_id),
            ).fetchone()
        return self._row_to_record(row) if row is not None else None

    def list_tasks(
        self,
        device_id: str,
        *,
        status: str | None = None,
        task_type: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        """分页列出某台设备的任务，最新的在前。

        Args:
            device_id: 设备标识。
            status: 按状态过滤。
            task_type: 按任务类型过滤。
            page: 页码，从 1 开始。
            page_size: 每页条数。

        Returns:
            （任务记录列表，总数）。
        """
        clauses = ["device_id = ?"]
        params: list[Any] = [device_id]
        if status:
            clauses.append("status = ?")
            params.append(status)
        if task_type:
            clauses.append("task_type = ?")
            params.append(task_type)
        where = " AND ".join(clauses)
        with self._lock:
            total = self._conn.execute(
                f"SELECT COUNT(*) FROM tasks WHERE {where}", params
            ).fetchone()[0]
            offset = (max(page, 1) - 1) * page_size
            rows = self._conn.execute(
                f"SELECT * FROM tasks WHERE {where} ORDER BY created_at DESC, rowid DESC"
                " LIMIT ? OFFSET ?",
                [*params, page_size, offset],
            ).fetchall()
        return [self._row_to_record(row) for row in rows], int(total)

    def unfinished_tasks(self) -> list[dict[str, Any]]:
        """列出所有还没结束的任务。

        Returns:
            任务记录列表。
        """
        placeholders = ", ".join("?" for _ in _TERMINAL_STATUSES)
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM tasks WHERE status NOT IN ({placeholders})",
                _TERMINAL_STATUSES,
            ).fetchall()
        return [self._row_to_record(row) for row in rows]

    def delete_finished_before(self, cutoff: str) -> int:
        """删除结束时间早于截止时间的已结束任务。

        Args:
            cutoff: 截止时间，ISO 8601 文本。

        Returns:
            删除的条数。
        """
        placeholders = ", ".join("?" for _ in _TERMINAL_STATUSES)
        with self._lock:
            cursor = self._conn.execute(
                f"DELETE FROM tasks WHERE status IN ({placeholders})"
                " AND ended_at IS NOT NULL AND ended_at < ?",
                [*_TERMINAL_STATUSES, cutoff],
            )
            self._conn.commit()
        return cursor.rowcount

    def close(self) -> None:
        """关闭账本。"""
        with self._lock:
            self._conn.close()
```

- [x] **Step 4: 实现任务管理器**

新建 `device-gateway/gateway/tasks.py`：

```python
"""任务管理器：任务状态机、幂等与每台设备串行执行。"""

import logging
import threading
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from jsonschema import Draft202012Validator

from gateway.device_base import Device, TaskContext, TaskTypeSpec
from gateway.envelope import now_text
from gateway.errors import DeviceError, DeviceUnreachable, TaskCanceled
from gateway.store import TaskStore

logger = logging.getLogger(__name__)

TERMINAL_STATES: frozenset[str] = frozenset({"COMPLETED", "FAILED", "CANCELED"})
RESTART_ERROR: dict[str, str] = {"code": "E-GATEWAY-01", "message": "网关重启，任务被中断"}
CANCELED_ERROR: dict[str, str] = {"code": "E-CANCELED", "message": "任务被停止"}
UNREACHABLE_ERROR_CODE = "E-UNREACHABLE"
PACKAGE_ERROR_CODE = "E-GATEWAY-02"
SHUTDOWN_WAIT_SECONDS = 5.0


class TaskError(Exception):
    """任务接口按标准业务码返回的错误。"""

    def __init__(self, message: str, *, code: int) -> None:
        """初始化任务错误。

        Args:
            message: 面向用户的中文说明。
            code: 标准业务码。
        """
        super().__init__(message)
        self.message = message
        self.code = code


def public_task(record: dict[str, Any]) -> dict[str, Any]:
    """把账本里的任务记录整理成标准 4.5 节的任务对象。

    去掉内部字段 device_id 与结果本体 result。

    Args:
        record: 账本记录。

    Returns:
        任务对象。
    """
    return {
        "task_id": record["task_id"],
        "client_task_id": record.get("client_task_id"),
        "task_type": record["task_type"],
        "status": record["status"],
        "progress": int(record.get("progress") or 0),
        "step": record.get("step") or "",
        "eta": None,
        "params": record.get("params") or {},
        "error": record.get("error"),
        "created_at": record["created_at"],
        "started_at": record.get("started_at"),
        "ended_at": record.get("ended_at"),
        "result_ready": bool(record.get("result_ready")),
    }


class TaskManager:
    """管理所有设备的任务：创建、启动、停止、查询，以及每台设备串行执行。"""

    def __init__(self, store: TaskStore) -> None:
        """初始化任务管理器。

        Args:
            store: 任务账本。
        """
        self._store = store
        self._lock = threading.RLock()
        # 设备标识 → 正在执行的任务 ID
        self._running: dict[str, str] = {}
        # 任务 ID → 任务上下文
        self._contexts: dict[str, TaskContext] = {}
        # 任务 ID → 工作线程
        self._threads: dict[str, threading.Thread] = {}

    def create_task(self, device: Device, payload: dict[str, Any]) -> dict[str, Any]:
        """校验并创建任务。

        Args:
            device: 设备。
            payload: 下发任务的请求体，含 task_type、params、auto_start、client_task_id。

        Returns:
            任务对象。

        Raises:
            TaskError: 任务类型或参数不合法（40001），或设备忙（41002）。
        """
        task_type = str(payload.get("task_type") or "").strip()
        spec = device.task_types().get(task_type)
        if spec is None:
            raise TaskError(f"不支持的任务类型：{task_type or '（空）'}", code=40001)
        params = payload.get("params")
        if params is None:
            params = {}
        if not isinstance(params, dict):
            raise TaskError("任务参数不合法：params 必须是对象", code=40001)
        self._validate_params(spec, params)
        auto_start = payload.get("auto_start", False)
        if not isinstance(auto_start, bool):
            raise TaskError("任务参数不合法：auto_start 必须是布尔值", code=40001)
        client_task_id = str(payload.get("client_task_id") or "").strip() or None
        with self._lock:
            if client_task_id:
                existing = self._store.find_by_client_task_id(
                    device.device_id, client_task_id
                )
                if existing is not None:
                    return public_task(existing)
            self._assert_not_busy(device)
            record = {
                "task_id": f"T-{uuid4().hex[:12].upper()}",
                "device_id": device.device_id,
                "client_task_id": client_task_id,
                "task_type": task_type,
                "status": "RUNNING" if auto_start else "CREATED",
                "progress": 0,
                "step": "",
                "params": params,
                "error": None,
                "result": None,
                "result_ready": False,
                "created_at": now_text(),
                "started_at": now_text() if auto_start else None,
                "ended_at": None,
            }
            self._store.insert(record)
            if auto_start:
                self._launch(device, record, spec)
        return public_task(self._store.get(record["task_id"]) or record)

    def start_task(self, device: Device, task_id: str) -> dict[str, Any]:
        """启动一个还没开始的任务；已在执行的原样返回。

        Args:
            device: 设备。
            task_id: 任务 ID。

        Returns:
            任务对象。

        Raises:
            TaskError: 任务不存在（40401）、已是终态（40901）或设备忙（41002）。
        """
        with self._lock:
            record = self._get_record(device, task_id)
            if record["status"] in TERMINAL_STATES:
                raise TaskError(
                    f"状态冲突：任务已是终态 {record['status']}，不能启动", code=40901
                )
            if record["status"] == "RUNNING":
                return public_task(record)
            self._assert_not_busy(device)
            spec = device.task_types().get(record["task_type"])
            if spec is None:
                raise TaskError(
                    f"设备已不再支持任务类型 {record['task_type']}", code=50001
                )
            started_at = now_text()
            self._store.update(task_id, status="RUNNING", started_at=started_at)
            record.update(status="RUNNING", started_at=started_at)
            self._launch(device, record, spec)
        return public_task(record)

    def stop_task(self, device: Device, task_id: str) -> dict[str, Any]:
        """停止一个未结束的任务。

        还没启动的任务立即记为 CANCELED。执行中的任务发出停止请求后立即返回，
        不等设备真正停下；任务方法退出后才落为 CANCELED，如果它在停止生效前已经
        正常结束，就保持原来的终态。

        Args:
            device: 设备。
            task_id: 任务 ID。

        Returns:
            停止请求发出时的任务对象。

        Raises:
            TaskError: 任务不存在（40401）或已是终态（40901）。
        """
        with self._lock:
            record = self._get_record(device, task_id)
            if record["status"] in TERMINAL_STATES:
                raise TaskError(
                    f"状态冲突：任务已是终态 {record['status']}，不能停止", code=40901
                )
            if record["status"] == "CREATED":
                self._finish(
                    task_id,
                    status="CANCELED",
                    ended_at=now_text(),
                    error=dict(CANCELED_ERROR),
                )
                return public_task(self._store.get(task_id) or record)
            context = self._contexts.get(task_id)
            if context is not None:
                self._store.update(task_id, step="停止中")
                record["step"] = "停止中"
        if context is not None:
            # 在锁外执行停止函数：它可能要调厂商接口，不能拖住其它设备
            context.request_cancel()
        return public_task(record)
```

接着在 `gateway/tasks.py` 末尾追加：

```python

    def get_task(self, device: Device, task_id: str) -> dict[str, Any]:
        """返回任务对象。

        Args:
            device: 设备。
            task_id: 任务 ID。

        Returns:
            任务对象。

        Raises:
            TaskError: 任务不存在（40401）。
        """
        return public_task(self._get_record(device, task_id))

    def list_tasks(
        self,
        device: Device,
        *,
        status: str | None = None,
        task_type: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        """分页列出设备的任务，最新的在前。

        Args:
            device: 设备。
            status: 按状态过滤。
            task_type: 按任务类型过滤。
            page: 页码，从 1 开始。
            page_size: 每页条数。

        Returns:
            （任务对象列表，总数）。
        """
        records, total = self._store.list_tasks(
            device.device_id,
            status=status,
            task_type=task_type,
            page=page,
            page_size=page_size,
        )
        return [public_task(record) for record in records], total

    def get_results(self, device: Device, task_id: str) -> dict[str, Any]:
        """返回任务结果，结构见标准 4.6 节。

        Args:
            device: 设备。
            task_id: 任务 ID。

        Returns:
            含 task_id、status、metrics、data、file_ids 的字典。

        Raises:
            TaskError: 任务不存在（40401），或任务未结束、结果未就绪（40901）。
        """
        record = self._get_record(device, task_id)
        if record["status"] not in TERMINAL_STATES or not record.get("result_ready"):
            raise TaskError("状态冲突：任务结果尚未就绪", code=40901)
        result = record.get("result")
        if result is None:
            data: dict[str, Any] = {}
        elif isinstance(result, dict):
            data = result
        else:
            # 标准要求数据部分是对象；设备包返回了别的类型时包一层
            data = {"value": result}
        task = public_task(record)
        return {
            "task_id": task_id,
            "status": record["status"],
            "metrics": [],
            "data": data,
            "file_ids": [str(item.get("file_id")) for item in self.list_files(device, task)],
        }

    def list_files(self, device: Device, task: dict[str, Any]) -> list[dict[str, Any]]:
        """返回任务的结果文件清单。

        Args:
            device: 设备。
            task: 任务对象。

        Returns:
            文件对象列表。

        Raises:
            TaskError: 设备包读取文件清单出错（50001）。
        """
        try:
            files = device.list_files(task)
        except Exception:  # noqa: BLE001 - 设备包的异常转成标准错误码
            logger.exception("设备 %s 读取任务 %s 的文件清单出错", device.device_id, task.get("task_id"))
            raise TaskError("读取任务文件清单失败", code=50001) from None
        return [item for item in files or [] if isinstance(item, dict)]

    def recover_after_restart(self) -> int:
        """把上次进程遗留的未结束任务标为失败，并注明原因。

        Returns:
            被标记的任务数。
        """
        recovered = self._store.unfinished_tasks()
        for record in recovered:
            self._finish(
                record["task_id"],
                status="FAILED",
                ended_at=now_text(),
                error=dict(RESTART_ERROR),
            )
        return len(recovered)

    def cleanup(self, retention_days: int) -> int:
        """删除超过保留天数的已结束任务。

        Args:
            retention_days: 保留天数。

        Returns:
            删除的条数。
        """
        cutoff = (
            datetime.now(timezone.utc) - timedelta(days=retention_days)
        ).isoformat(timespec="seconds")
        return self._store.delete_finished_before(cutoff)

    def current_task_id(self, device_id: str) -> str | None:
        """返回设备正在执行的任务 ID。

        Args:
            device_id: 设备标识。

        Returns:
            任务 ID；没有任务在执行时为 None。
        """
        with self._lock:
            return self._running.get(device_id)

    def shutdown(self, wait_seconds: float = SHUTDOWN_WAIT_SECONDS) -> None:
        """停止并等待在跑的任务线程。

        等不到的不强杀：它们由下次启动时的 recover_after_restart 标为失败。

        Args:
            wait_seconds: 每个线程最多等待的秒数。
        """
        with self._lock:
            threads = list(self._threads.values())
        for thread in threads:
            thread.join(timeout=max(float(wait_seconds), 0.0))

    @staticmethod
    def _validate_params(spec: TaskTypeSpec, params: dict[str, Any]) -> None:
        """按任务类型的参数定义做完整校验。

        Args:
            spec: 任务类型。
            params: 任务参数。

        Raises:
            TaskError: 参数不符合定义（40001），说明是中文并点出参数名。
        """
        required = spec.params_schema.get("required") or []
        missing = [str(name) for name in required if name not in params]
        if missing:
            raise TaskError(
                f"任务参数不合法：缺少必填参数 {', '.join(missing)}", code=40001
            )
        errors = sorted(
            Draft202012Validator(spec.params_schema).iter_errors(params),
            key=lambda error: str(list(error.absolute_path)),
        )
        if not errors:
            return
        first = errors[0]
        path = ".".join(str(part) for part in first.absolute_path) or "params"
        if first.validator == "type":
            expected = first.validator_value
            if not isinstance(expected, list):
                expected = [expected]
            raise TaskError(
                f"任务参数不合法：{path} 应为 {' 或 '.join(map(str, expected))}", code=40001
            )
        if first.validator == "enum":
            choices = ", ".join(map(str, first.validator_value or []))
            raise TaskError(f"任务参数不合法：{path} 只能取 {choices}", code=40001)
        raise TaskError(f"任务参数不合法：{path} {first.message}", code=40001)

    def _assert_not_busy(self, device: Device) -> None:
        """设备有任务在执行时拒绝。调用方需已持有 self._lock。

        Args:
            device: 设备。

        Raises:
            TaskError: 设备忙（41002）。
        """
        running = self._running.get(device.device_id)
        if running is not None:
            raise TaskError(
                f"设备正在执行任务 {running}，不能同时执行多个任务", code=41002
            )

    def _finish(self, task_id: str, **fields: Any) -> None:
        """写入任务的终态，并把结果标记为就绪。

        Args:
            task_id: 任务 ID。

        Raises:
            ValueError: 出现了账本不支持的列，说明调用方传错了字段。
        """
        self._store.update(task_id, result_ready=True, **fields)

    def _get_record(self, device: Device, task_id: str) -> dict[str, Any]:
        """取属于这台设备的任务记录。

        Args:
            device: 设备。
            task_id: 任务 ID。

        Returns:
            账本记录。

        Raises:
            TaskError: 任务不存在，或不属于这台设备（40401）。
        """
        record = self._store.get(task_id)
        if record is None or record.get("device_id") != device.device_id:
            raise TaskError(f"任务不存在：{task_id}", code=40401)
        return record

    def _launch(
        self, device: Device, record: dict[str, Any], spec: TaskTypeSpec
    ) -> None:
        """为任务起工作线程。调用方需已持有 self._lock。

        Args:
            device: 设备。
            record: 账本记录。
            spec: 任务类型。
        """
        task_id = record["task_id"]
        context = TaskContext(
            task_id,
            dict(record.get("params") or {}),
            on_progress=lambda progress, step: self._store.update(
                task_id, progress=progress, step=step
            ),
        )
        thread = threading.Thread(
            target=self._run_task,
            args=(device, task_id, spec, context),
            name=f"task-{device.device_id}-{task_id}",
            daemon=True,
        )
        self._contexts[task_id] = context
        self._threads[task_id] = thread
        self._running[device.device_id] = task_id
        thread.start()

    def _run_task(
        self,
        device: Device,
        task_id: str,
        spec: TaskTypeSpec,
        context: TaskContext,
    ) -> None:
        """在工作线程里执行任务方法，并把结果写成终态。

        任务方法正常返回记为 COMPLETED；抛 TaskCanceled 记为 CANCELED；
        抛 DeviceError、DeviceUnreachable 或其它异常记为 FAILED 并带上原因。

        Args:
            device: 设备。
            task_id: 任务 ID。
            spec: 任务类型。
            context: 任务上下文。
        """
        try:
            data = spec.run(context.params, context)
            status, error = "COMPLETED", None
        except TaskCanceled:
            status, error, data = "CANCELED", dict(CANCELED_ERROR), None
        except DeviceError as exc:
            status, error, data = "FAILED", {"code": exc.code, "message": exc.message}, None
        except DeviceUnreachable as exc:
            status, error, data = (
                "FAILED",
                {"code": UNREACHABLE_ERROR_CODE, "message": exc.message},
                None,
            )
        except Exception as exc:  # noqa: BLE001 - 设备包的任何异常都不能拖垮网关
            logger.exception("设备 %s 的任务 %s 执行出错", device.device_id, task_id)
            status, error, data = (
                "FAILED",
                {"code": PACKAGE_ERROR_CODE, "message": f"设备包执行出错：{exc}"},
                None,
            )
        with self._lock:
            fields: dict[str, Any] = {
                "status": status,
                "step": "",
                "ended_at": now_text(),
                "error": error,
                "result": data,
            }
            if status == "COMPLETED":
                fields["progress"] = 100
            self._finish(task_id, **fields)
            if self._running.get(device.device_id) == task_id:
                self._running.pop(device.device_id)
            self._contexts.pop(task_id, None)
            self._threads.pop(task_id, None)
```

- [x] **Step 5: 运行测试，确认通过**

Run: `cd E:/github_project/SpecLabOS/device-gateway && conda run -n SpecLabOS python -m pytest -q`
Expected: `55 passed`。

- [x] **Step 6: 提交**

```bash
cd E:/github_project/SpecLabOS
git add device-gateway
git commit -m "新增任务账本与任务管理器" -m "- SQLite 任务账本：任务记录、幂等键唯一索引、列表与到期清理
- 任务管理器：参数校验、幂等创建、每台设备串行执行、启动与停止
- 重启后把遗留的未结束任务标为失败并注明原因"
```

### Task 4: 标准接口路由与应用装配

**Files:**
- Create: `device-gateway/gateway/routes.py`
- Create: `device-gateway/gateway/app.py`
- Create: `device-gateway/main.py`
- Modify: `device-gateway/tests/support.py`
- Create: `device-gateway/tests/conftest.py`
- Test: `device-gateway/tests/test_routes.py`、`device-gateway/tests/test_app.py`

**Interfaces:**
- Consumes: Task 1 的 `ApiError`、`ok`、`error_body`、`HTTP_STATUS_BY_CODE`、`ConfigError`、`load_config`；Task 2 的 `Device`、`LoadedDevice`、`build_devices`、`DEFAULT_DEVICES_DIR`；Task 3 的 `TaskManager`、`TaskError`、`public_task`。
- Produces:
  - `gateway.routes`：`device_router(device: Device, manager: TaskManager, require_token: Callable) -> APIRouter`、`device_summary(loaded: LoadedDevice) -> dict`。
  - `gateway.app`：`GATEWAY_VERSION`（值是 `"0.1.0"`）、`build_auth_dependency(config: AuthConfig) -> Callable`、`create_app(config_path: str | Path | None = None, *, devices_dir: Path | None = None, start_background: bool = True) -> FastAPI`、`RetentionRunner(manager: TaskManager, retention_days: int)`（方法 `start()`、`stop()`，属性 `is_running`）。
  - 应用的 `state` 上有 `config`、`store`、`manager`、`loaded_devices`（`list[LoadedDevice]`）。
  - 网关级接口：`GET /api/v1/health` 返回 `ok({"status": "ok", "version": 网关版本})`，不需要鉴权；`GET /api/v1/devices` 返回 `ok({"items": [设备清单条目]})`。
  - `tests.support`：`prepare_demo_package(tmp_path: Path) -> Path`、`build_app(tmp_path, devices=None, *, token_env="", devices_dir=None, store_path=":memory:") -> FastAPI`。
  - `tests.conftest.py` 的夹具 `gateway`：有 `app`、`client`、`device`、`manager` 四个属性。

- [x] **Step 1: 扩充测试辅助并加公共夹具**

在 `device-gateway/tests/support.py` 里，把顶部（从文件开头到 `TEMPLATE_DIR` 那一行，`def write_config` 之前）改成下面这样，并在文件末尾追加两个函数：

```python
"""测试辅助：写配置、复制模板包、装配应用、起假的厂商服务。"""

import shutil
from pathlib import Path

import yaml
from fastapi import FastAPI

from gateway.app import create_app

ROOT_DIR = Path(__file__).resolve().parent.parent
TEMPLATE_DIR = ROOT_DIR / "devices" / "_template"
```

```python


def prepare_demo_package(tmp_path: Path) -> Path:
    """把设备包模板复制成 tmp_path/devices/demo。

    Args:
        tmp_path: 临时目录。

    Returns:
        设备包根目录。
    """
    devices_dir = tmp_path / "devices"
    shutil.copytree(TEMPLATE_DIR, devices_dir / "demo", dirs_exist_ok=True)
    return devices_dir


def build_app(
    tmp_path: Path,
    devices: dict | None = None,
    *,
    token_env: str = "",
    devices_dir: Path | None = None,
    store_path: str = ":memory:",
) -> FastAPI:
    """用临时配置装配一个网关应用。

    Args:
        tmp_path: 临时目录。
        devices: devices 一节的内容；为 None 时装一台来自模板包的设备 demo-01。
        token_env: 存放访问令牌的环境变量名。
        devices_dir: 设备包根目录；为 None 时用临时目录里复制的模板包。
        store_path: 任务账本路径。

    Returns:
        网关应用。
    """
    if devices is None:
        devices = {"demo-01": {"package": "demo"}}
    if devices_dir is None:
        devices_dir = prepare_demo_package(tmp_path)
    config_file = write_config(
        tmp_path / "gateway.yaml",
        devices,
        token_env=token_env,
        store_path=store_path,
    )
    return create_app(
        config_file,
        devices_dir=devices_dir,
        start_background=False,
    )
```

新建 `device-gateway/tests/conftest.py`：

```python
"""框架测试的公共夹具。"""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from tests.support import build_app


@pytest.fixture
def gateway(tmp_path):
    """提供装配好的网关应用、测试客户端，以及应用里唯一的那台设备。"""
    app = build_app(tmp_path)
    client = TestClient(app)
    loaded = app.state.loaded_devices[0]
    bundle = SimpleNamespace(
        app=app,
        client=client,
        device=loaded.device,
        manager=app.state.manager,
    )
    yield bundle
    app.state.manager.shutdown(wait_seconds=0)
```

- [x] **Step 2: 写失败的测试**

新建 `device-gateway/tests/test_routes.py`：

```python
"""每台设备的标准接口路由测试。"""

import time

import pytest
from fastapi.testclient import TestClient

from gateway.errors import DeviceError, DeviceUnreachable
from tests.support import build_app

PREFIX = "/d/demo-01/api/v1"
TERMINAL = ("COMPLETED", "FAILED", "CANCELED")


def _create(client, task_type: str, params: dict | None = None, **extra) -> dict:
    """下发一个自动启动的任务，返回任务对象。"""
    response = client.post(
        f"{PREFIX}/tasks",
        json={"task_type": task_type, "params": params or {}, "auto_start": True, **extra},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def _wait_terminal(client, task_id: str) -> dict:
    """轮询到任务进入终态。"""
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        task = client.get(f"{PREFIX}/tasks/{task_id}").json()["data"]
        if task["status"] in TERMINAL:
            return task
        time.sleep(0.02)
    raise AssertionError("等待任务进入终态超时")


def test_device_info_follows_envelope(gateway) -> None:
    """设备信息接口返回标准包络，带能力声明与任务类型清单。"""
    response = gateway.client.get(f"{PREFIX}/device/info")

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 0
    assert body["data"]["device_id"] == "demo-01"
    assert body["data"]["api_version"] == "1.0"
    assert body["data"]["capabilities"] == [
        "task.create",
        "task.stop",
        "task.start",
        "task.list",
    ]
    assert [item["task_type"] for item in body["data"]["task_types"]] == [
        "fail",
        "long_run",
        "measure",
    ]


def test_device_status_is_idle_then_busy(gateway) -> None:
    """没有任务时状态是 IDLE；有任务在执行时是 BUSY 并带当前任务 ID。"""
    idle = gateway.client.get(f"{PREFIX}/device/status").json()["data"]

    assert idle["status"] == "IDLE"
    assert idle["current_task_id"] is None
    assert idle["device_id"] == "demo-01"
    assert idle["error"] is None
    assert idle["updated_at"]

    running = _create(gateway.client, "long_run", {"seconds": 1})

    busy = gateway.client.get(f"{PREFIX}/device/status").json()["data"]
    assert busy["status"] == "BUSY"
    assert busy["current_task_id"] == running["task_id"]


def test_short_task_lifecycle_over_http(gateway) -> None:
    """下发、查询、取结果、列文件、下载文件，一次走通。"""
    created = _create(gateway.client, "measure", {"sample": "S-001"})

    final = _wait_terminal(gateway.client, created["task_id"])
    assert final["status"] == "COMPLETED"
    assert final["result_ready"] is True
    assert final["params"] == {"sample": "S-001"}

    results = gateway.client.get(f"{PREFIX}/tasks/{created['task_id']}/results").json()["data"]
    assert results["status"] == "COMPLETED"
    assert results["data"]["sample"] == "S-001"
    assert results["file_ids"] == ["F-0001"]

    files = gateway.client.get(f"{PREFIX}/tasks/{created['task_id']}/files").json()["data"]
    assert files["total"] == 1
    assert files["items"][0]["name"] == f"{created['task_id']}-result.csv"

    download = gateway.client.get(
        f"{PREFIX}/tasks/{created['task_id']}/files/F-0001/download"
    )
    assert download.status_code == 200
    assert download.content == f"task,{created['task_id']}\nstatus,COMPLETED\n".encode("utf-8")
    assert download.headers["content-type"].startswith("text/csv")
    assert download.headers["content-disposition"] == (
        f'attachment; filename="{created["task_id"]}-result.csv"'
    )


def test_download_unknown_file_returns_40401(gateway) -> None:
    """文件不存在时返回 40401。"""
    created = _create(gateway.client, "measure", {"sample": "S-002"})
    _wait_terminal(gateway.client, created["task_id"])

    response = gateway.client.get(f"{PREFIX}/tasks/{created['task_id']}/files/F-9999/download")

    assert response.status_code == 404
    assert response.json()["code"] == 40401


def test_results_before_ready_returns_40901(gateway) -> None:
    """任务还没结束时取结果返回 40901。"""
    created = _create(gateway.client, "long_run", {"seconds": 1})

    response = gateway.client.get(f"{PREFIX}/tasks/{created['task_id']}/results")

    assert response.status_code == 409
    assert response.json()["code"] == 40901


def test_unknown_task_returns_40401(gateway) -> None:
    """查不存在的任务返回 40401。"""
    response = gateway.client.get(f"{PREFIX}/tasks/T-NOPE0000000")

    assert response.status_code == 404
    assert response.json()["code"] == 40401
```

接着在 `device-gateway/tests/test_routes.py` 末尾追加：

```python


def test_stop_created_task_and_stop_again(gateway) -> None:
    """停止还没启动的任务立即变成 CANCELED；再停止返回 40901。"""
    created = _create(gateway.client, "measure", {"sample": "S-003"}, auto_start=False)

    stopped = gateway.client.post(f"{PREFIX}/tasks/{created['task_id']}/stop")

    assert stopped.status_code == 200
    assert stopped.json()["data"]["status"] == "CANCELED"
    again = gateway.client.post(f"{PREFIX}/tasks/{created['task_id']}/stop")
    assert again.status_code == 409
    assert again.json()["code"] == 40901


def test_start_created_task(gateway) -> None:
    """不自动启动的任务停在 CREATED，调用启动接口后执行到完成。"""
    created = _create(gateway.client, "measure", {"sample": "S-004"}, auto_start=False)

    started = gateway.client.post(f"{PREFIX}/tasks/{created['task_id']}/start")

    assert started.status_code == 200
    assert started.json()["data"]["status"] == "RUNNING"
    assert _wait_terminal(gateway.client, created["task_id"])["status"] == "COMPLETED"


@pytest.mark.parametrize(
    "method, path",
    [
        ("post", "/tasks/{task_id}/pause"),
        ("post", "/tasks/{task_id}/resume"),
        ("delete", "/tasks/{task_id}"),
        ("get", "/methods"),
    ],
)
def test_unsupported_actions_return_41001(gateway, method: str, path: str) -> None:
    """没实现的标准动作被调用时返回 41001。"""
    created = _create(gateway.client, "measure", {"sample": "S-005"}, auto_start=False)

    response = getattr(gateway.client, method)(
        f"{PREFIX}{path.format(task_id=created['task_id'])}"
    )

    assert response.status_code == 405
    assert response.json()["code"] == 41001


def test_task_list_filters_and_paginates(gateway) -> None:
    """任务列表可过滤、分页，响应是标准包络里的分页结构。"""
    for index in range(3):
        created = _create(gateway.client, "measure", {"sample": f"S-01{index}"})
        _wait_terminal(gateway.client, created["task_id"])

    page = gateway.client.get(
        f"{PREFIX}/tasks", params={"page": 1, "page_size": 2}
    ).json()["data"]
    assert page["total"] == 3
    assert len(page["items"]) == 2
    assert page["page"] == 1
    assert page["page_size"] == 2
    assert "result" not in page["items"][0]

    filtered = gateway.client.get(
        f"{PREFIX}/tasks", params={"status": "FAILED"}
    ).json()["data"]
    assert filtered["total"] == 0

    too_big = gateway.client.get(f"{PREFIX}/tasks", params={"page_size": 101})
    assert too_big.status_code == 400
    assert too_big.json()["code"] == 40001


def test_invalid_params_return_40001_in_envelope(gateway) -> None:
    """任务参数不符合定义时返回 40001，说明是中文。"""
    response = gateway.client.post(
        f"{PREFIX}/tasks", json={"task_type": "measure", "params": {}}
    )

    assert response.status_code == 400
    body = response.json()
    assert body["code"] == 40001
    assert body["message"] == "任务参数不合法：缺少必填参数 sample"
    assert body["data"] is None


def test_malformed_body_returns_40001(gateway) -> None:
    """请求体不是对象时返回 40001 的标准包络，而不是框架默认的 422。"""
    response = gateway.client.post(f"{PREFIX}/tasks", json="not-an-object")

    assert response.status_code == 400
    assert response.json()["code"] == 40001


def test_busy_device_returns_41002(gateway) -> None:
    """设备有任务在执行时，再下发任务返回 41002。"""
    _create(gateway.client, "long_run", {"seconds": 1})

    response = gateway.client.post(
        f"{PREFIX}/tasks",
        json={"task_type": "measure", "params": {"sample": "S-006"}, "auto_start": True},
    )

    assert response.status_code == 409
    assert response.json()["code"] == 41002


def test_stopping_running_task_returns_quickly(gateway) -> None:
    """停止执行中的任务：接口很快返回，任务最终是 CANCELED。"""
    created = _create(gateway.client, "long_run", {"seconds": 5})

    started = time.monotonic()
    response = gateway.client.post(f"{PREFIX}/tasks/{created['task_id']}/stop")

    assert time.monotonic() - started < 3
    assert response.status_code == 200
    assert _wait_terminal(gateway.client, created["task_id"])["status"] == "CANCELED"


def test_status_unreachable_returns_50001(gateway, monkeypatch) -> None:
    """设备接口不可达时，状态接口返回 50001。"""

    def unreachable() -> dict:
        """模拟设备接口不可达。"""
        raise DeviceUnreachable("设备接口不可达：127.0.0.1:7001")

    monkeypatch.setattr(gateway.device, "get_status", unreachable)

    response = gateway.client.get(f"{PREFIX}/device/status")

    assert response.status_code == 500
    body = response.json()
    assert body["code"] == 50001
    assert body["message"] == "设备接口不可达：127.0.0.1:7001"


def test_status_device_error_returns_42001(gateway, monkeypatch) -> None:
    """设备侧业务错误返回 42001。"""

    def broken() -> dict:
        """模拟设备异常。"""
        raise DeviceError("探头温度超限")

    monkeypatch.setattr(gateway.device, "get_status", broken)

    response = gateway.client.get(f"{PREFIX}/device/status")

    assert response.status_code == 422
    assert response.json()["code"] == 42001
    assert response.json()["message"] == "探头温度超限"


def test_status_unexpected_error_maps_to_50001_without_breaking_others(tmp_path, monkeypatch) -> None:
    """设备包读状态时抛了未预期的异常：状态接口返回 50001，本设备其它接口与别的设备照常。"""
    app = build_app(
        tmp_path,
        {"demo-01": {"package": "demo"}, "demo-02": {"package": "demo"}},
    )
    client = TestClient(app)

    def exploded() -> dict:
        """模拟设备包里的未预期异常。"""
        raise RuntimeError("设备包内部出错")

    monkeypatch.setattr(app.state.loaded_devices[0].device, "get_status", exploded)

    status = client.get("/d/demo-01/api/v1/device/status")
    assert status.status_code == 500
    assert status.json()["code"] == 50001

    # 同一台设备的其它接口照常
    assert client.get("/d/demo-01/api/v1/device/info").status_code == 200
    created = client.post(
        "/d/demo-01/api/v1/tasks",
        json={"task_type": "measure", "params": {"sample": "S-007"}, "auto_start": True},
    ).json()["data"]
    # 别的设备照常
    assert client.get("/d/demo-02/api/v1/device/status").json()["data"]["status"] == "IDLE"
    deadline = time.monotonic() + 5
    final = None
    while time.monotonic() < deadline:
        final = client.get(f"/d/demo-01/api/v1/tasks/{created['task_id']}").json()["data"]
        if final["status"] == "COMPLETED":
            break
        time.sleep(0.02)
    assert final["status"] == "COMPLETED"
    app.state.manager.shutdown(wait_seconds=0)
```

新建 `device-gateway/tests/test_app.py`：

```python
"""网关级接口与应用装配测试：健康检查、设备清单、鉴权、重启恢复、到期清理线程。"""

import threading

from fastapi.testclient import TestClient

from gateway.app import GATEWAY_VERSION, RetentionRunner
from gateway.store import TaskStore
from gateway.tasks import TaskManager
from tests.support import build_app


def test_health_is_public_and_devices_require_token(tmp_path, monkeypatch) -> None:
    """健康检查不需要令牌；设备清单与设备接口没有令牌返回 40101，Bearer 与 API Key 都可以。"""
    monkeypatch.setenv("GATEWAY_TEST_TOKEN", "secret-token")
    app = build_app(tmp_path, token_env="GATEWAY_TEST_TOKEN")
    client = TestClient(app)

    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["data"] == {"status": "ok", "version": GATEWAY_VERSION}

    anonymous = client.get("/api/v1/devices")
    assert anonymous.status_code == 401
    assert anonymous.json()["code"] == 40101
    assert client.get("/d/demo-01/api/v1/device/info").status_code == 401

    bearer = client.get("/api/v1/devices", headers={"Authorization": "Bearer secret-token"})
    assert bearer.status_code == 200
    api_key = client.get("/api/v1/devices", headers={"X-API-Key": "secret-token"})
    assert api_key.status_code == 200
    wrong = client.get("/api/v1/devices", headers={"Authorization": "Bearer nope"})
    assert wrong.status_code == 401
    app.state.manager.shutdown(wait_seconds=0)


def test_devices_list_entries(tmp_path) -> None:
    """设备清单带齐平台发现所需的字段，info 与设备信息接口的内容一致。"""
    app = build_app(
        tmp_path,
        {
            "demo-01": {
                "package": "demo",
                "name": "示例设备一",
                "location": "A-101",
                "display_order": 2,
                "sim": True,
                "status_timeout_seconds": 2,
            }
        },
    )
    client = TestClient(app)

    body = client.get("/api/v1/devices").json()

    assert body["code"] == 0
    items = body["data"]["items"]
    assert len(items) == 1
    entry = items[0]
    assert entry["device_id"] == "demo-01"
    assert entry["device_type"] == "DemoSpectrometer"
    assert entry["vendor"] == "demo"
    assert entry["model"] == "Demo-1000"
    assert entry["name"] == "示例设备一"
    assert entry["location"] == "A-101"
    assert entry["category"] == "示例设备"
    assert entry["description"]
    assert entry["sim"] is True
    assert entry["display_order"] == 2
    assert entry["status_timeout_seconds"] == 2.0
    assert entry["base_path"] == "/d/demo-01"
    assert entry["info"] == client.get("/d/demo-01/api/v1/device/info").json()["data"]
    app.state.manager.shutdown(wait_seconds=0)


def test_auth_is_disabled_without_token(tmp_path, monkeypatch) -> None:
    """没配令牌变量名，或环境变量为空时不校验。"""
    monkeypatch.delenv("GATEWAY_TEST_TOKEN", raising=False)
    app = build_app(tmp_path, token_env="GATEWAY_TEST_TOKEN")
    client = TestClient(app)

    assert client.get("/api/v1/devices").status_code == 200
    assert client.get("/d/demo-01/api/v1/tasks").status_code == 200
    app.state.manager.shutdown(wait_seconds=0)


def test_disabled_instance_is_not_listed(tmp_path) -> None:
    """停用的实例不出现在清单里，也没有它的设备入口。"""
    app = build_app(
        tmp_path,
        {"demo-01": {"package": "demo"}, "demo-02": {"package": "demo", "enabled": False}},
    )
    client = TestClient(app)

    items = client.get("/api/v1/devices").json()["data"]["items"]
    assert [item["device_id"] for item in items] == ["demo-01"]
    assert client.get("/d/demo-02/api/v1/device/info").status_code == 404
    app.state.manager.shutdown(wait_seconds=0)


def test_restart_recovery_marks_unfinished_tasks(tmp_path) -> None:
    """用同一个账本再起一个应用时，上次没结束的任务标为失败并注明原因。"""
    store_path = str(tmp_path / "gateway.sqlite3")
    first = build_app(tmp_path, store_path=store_path)
    created = TestClient(first).post(
        "/d/demo-01/api/v1/tasks",
        json={"task_type": "measure", "params": {"sample": "S-001"}},
    ).json()["data"]
    assert created["status"] == "CREATED"
    first.state.manager.shutdown(wait_seconds=0)

    second = build_app(tmp_path, store_path=store_path)
    task = TestClient(second).get(f"/d/demo-01/api/v1/tasks/{created['task_id']}").json()["data"]

    assert task["status"] == "FAILED"
    assert task["error"] == {"code": "E-GATEWAY-01", "message": "网关重启，任务被中断"}
    second.state.manager.shutdown(wait_seconds=0)


def test_retention_runner_starts_once_and_stops() -> None:
    """到期清理线程能启动，重复启动不会多开线程，并且能停下。"""
    manager = TaskManager(TaskStore(":memory:"))
    runner = RetentionRunner(manager, retention_days=7)

    runner.start()
    runner.start()
    alive = sum(1 for thread in threading.enumerate() if thread.name == "task-retention")
    assert alive == 1
    assert runner.is_running is True

    runner.stop()

    assert runner.is_running is False
    manager.shutdown()
```

- [x] **Step 3: 运行测试，确认失败**

Run: `cd E:/github_project/SpecLabOS/device-gateway && conda run -n SpecLabOS python -m pytest -q tests/test_routes.py tests/test_app.py`
Expected: FAIL，报 `ModuleNotFoundError: No module named 'gateway.app'`。

- [x] **Step 4: 实现标准接口路由**

新建 `device-gateway/gateway/routes.py`：

```python
"""标准接口路由：每台设备一个路由器，以及放进设备清单的条目。"""

import logging
from typing import Any, Callable

from fastapi import APIRouter, Body, Depends, Query, Response

from gateway.device_base import Device
from gateway.envelope import ApiError, now_text, ok
from gateway.errors import DeviceError, DeviceUnreachable
from gateway.loader import LoadedDevice
from gateway.tasks import TaskError, TaskManager

logger = logging.getLogger(__name__)

MAX_PAGE_SIZE = 100
DEFAULT_PAGE_SIZE = 20
DEVICE_STATES = ("IDLE", "BUSY", "MAINTENANCE", "ERROR")


def device_router(
    device: Device,
    manager: TaskManager,
    require_token: Callable,
) -> APIRouter:
    """为一台设备建标准接口路由。

    路径与取值见 SLS-PR-01 第 4 章；暂停、继续、任务删除、方法模板这次没有实现，
    按标准对未声明的动作返回 41001。

    Args:
        device: 设备。
        manager: 任务管理器。
        require_token: 鉴权依赖。

    Returns:
        前缀是 /d/{device_id}/api/v1 的路由器。
    """
    router = APIRouter(
        prefix=f"/d/{device.device_id}/api/v1",
        tags=[device.device_id],
        dependencies=[Depends(require_token)],
    )

    @router.get("/device/info")
    def get_device_info() -> dict:
        """返回设备信息与能力声明。"""
        return ok(device.get_info())

    @router.get("/device/status")
    def get_device_status() -> dict:
        """返回设备实时工作状态。"""
        return ok(_device_status(device, manager))

    @router.post("/tasks")
    def create_task(payload: dict = Body(...)) -> dict:
        """校验并创建任务。"""
        return ok(_call(manager.create_task, device, payload))

    @router.get("/tasks")
    def list_tasks(
        status: str | None = None,
        task_type: str | None = None,
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    ) -> dict:
        """分页列出任务，可按状态与任务类型过滤。"""
        items, total = _call(
            manager.list_tasks,
            device,
            status=status,
            task_type=task_type,
            page=page,
            page_size=page_size,
        )
        return ok({"items": items, "page": page, "page_size": page_size, "total": total})

    @router.get("/tasks/{task_id}")
    def get_task(task_id: str) -> dict:
        """返回任务详情。"""
        return ok(_call(manager.get_task, device, task_id))

    @router.post("/tasks/{task_id}/start")
    def start_task(task_id: str) -> dict:
        """启动任务。"""
        return ok(_call(manager.start_task, device, task_id))

    @router.post("/tasks/{task_id}/stop")
    def stop_task(task_id: str) -> dict:
        """停止任务。"""
        return ok(_call(manager.stop_task, device, task_id))

    @router.post("/tasks/{task_id}/pause")
    def pause_task(task_id: str) -> dict:
        """暂停任务：这次没有实现，按标准返回 41001。"""
        raise ApiError("设备不支持该能力：暂停任务", code=41001)

    @router.post("/tasks/{task_id}/resume")
    def resume_task(task_id: str) -> dict:
        """继续任务：这次没有实现，按标准返回 41001。"""
        raise ApiError("设备不支持该能力：继续任务", code=41001)

    @router.delete("/tasks/{task_id}")
    def delete_task(task_id: str) -> dict:
        """删除任务：这次没有实现，按标准返回 41001。"""
        raise ApiError("设备不支持该能力：删除任务", code=41001)

    @router.get("/methods")
    def list_methods() -> dict:
        """方法模板：这次没有实现，按标准返回 41001。"""
        raise ApiError("设备不支持该能力：方法模板", code=41001)

    @router.get("/tasks/{task_id}/results")
    def get_results(task_id: str) -> dict:
        """返回任务结果；未就绪时返回 40901。"""
        return ok(_call(manager.get_results, device, task_id))

    @router.get("/tasks/{task_id}/files")
    def list_files(task_id: str) -> dict:
        """列出任务的结果文件。"""
        task = _call(manager.get_task, device, task_id)
        items = _call(manager.list_files, device, task)
        return ok({"items": items, "page": 1, "page_size": len(items), "total": len(items)})

    @router.get("/tasks/{task_id}/files/{file_id}/download")
    def download_file(task_id: str, file_id: str) -> Response:
        """下载一个结果文件，返回二进制流而不是包络。"""
        task = _call(manager.get_task, device, task_id)
        try:
            content, media_type = device.read_file(task, file_id)
        except KeyError:
            raise ApiError(f"文件不存在：{file_id}", code=40401) from None
        filename = next(
            (
                str(item.get("name"))
                for item in device.list_files(task)
                if str(item.get("file_id")) == file_id
            ),
            file_id,
        )
        return Response(
            content=content,
            media_type=media_type,
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Content-Length": str(len(content)),
            },
        )

    return router


def device_summary(loaded: LoadedDevice) -> dict:
    """把一台加载好的设备整理成设备清单里的一条。

    Args:
        loaded: 加载好的设备。

    Returns:
        含设备标识、类型、名称、入口路径与设备信息的字典。
    """
    device = loaded.device
    instance = loaded.instance
    profile = loaded.profile
    return {
        "device_id": device.device_id,
        "device_type": profile.device_type,
        "vendor": profile.vendor,
        "model": profile.model,
        "name": instance.name,
        "location": instance.location,
        "category": profile.category,
        "description": profile.description,
        "sim": instance.sim,
        "display_order": instance.display_order,
        "status_timeout_seconds": instance.status_timeout_seconds,
        "base_path": f"/d/{device.device_id}",
        "info": device.get_info(),
    }
```

接着在 `gateway/routes.py` 末尾追加：

```python


def _call(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """执行任务接口的操作，把 TaskError 转成带业务码的接口错误。

    Args:
        fn: 任务管理器的方法。
        args: 位置参数。
        kwargs: 关键字参数。

    Returns:
        方法的返回值。

    Raises:
        ApiError: 任务管理器抛出的业务错误。
    """
    try:
        return fn(*args, **kwargs)
    except TaskError as exc:
        raise ApiError(exc.message, code=exc.code) from exc


def _device_status(device: Device, manager: TaskManager) -> dict:
    """读取设备状态，并整理成标准 3.1 节的设备状态对象。

    设备接口不可达按 50001 返回，平台据此把设备标为离线；设备侧异常按 42001。

    Args:
        device: 设备。
        manager: 任务管理器，用来判断设备是否有任务在执行。

    Returns:
        设备状态对象。

    Raises:
        ApiError: 读取状态失败。
    """
    try:
        status = dict(device.get_status() or {})
    except DeviceUnreachable as exc:
        raise ApiError(exc.message, code=50001) from exc
    except DeviceError as exc:
        raise ApiError(exc.message, code=42001) from exc
    except Exception:  # noqa: BLE001 - 设备包的异常也要转成标准包络
        logger.exception("设备 %s 读取状态出错", device.device_id)
        raise ApiError("读取设备状态时设备包出错", code=50001) from None
    current = manager.current_task_id(device.device_id)
    if current is not None:
        status["status"] = "BUSY"
    if status.get("status") not in DEVICE_STATES:
        status["status"] = "IDLE"
    status["device_id"] = device.device_id
    status["current_task_id"] = current
    status.setdefault("error", None)
    status.setdefault("components", [])
    status.setdefault("updated_at", now_text())
    return status
```

- [x] **Step 5: 实现应用装配与入口**

新建 `device-gateway/gateway/app.py`：

```python
"""应用装配：加载配置与设备包，挂路由，处理鉴权与错误。"""

import logging
import os
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from threading import Event, Thread

from fastapi import Depends, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from gateway.config import AuthConfig, load_config
from gateway.envelope import HTTP_STATUS_BY_CODE, ApiError, error_body, ok
from gateway.loader import DEFAULT_DEVICES_DIR, build_devices
from gateway.routes import device_router, device_summary
from gateway.store import TaskStore
from gateway.tasks import TaskManager

logger = logging.getLogger(__name__)

GATEWAY_VERSION = "0.1.0"
RETENTION_CHECK_SECONDS = 86400.0


class RetentionRunner:
    """每天清理一次到期的已结束任务。"""

    def __init__(self, manager: TaskManager, retention_days: int) -> None:
        """初始化清理线程。

        Args:
            manager: 任务管理器。
            retention_days: 已结束任务的保留天数。
        """
        self._manager = manager
        self._retention_days = retention_days
        self._stop_event = Event()
        self._thread: Thread | None = None

    @property
    def is_running(self) -> bool:
        """线程是否在运行。"""
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        """启动后台清理线程。"""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = Thread(target=self._loop, name="task-retention", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """停止后台清理线程。"""
        self._stop_event.set()
        thread = self._thread
        self._thread = None
        if thread is not None and thread.is_alive():
            thread.join(timeout=2)

    def _loop(self) -> None:
        """按固定周期清理到期任务。"""
        while not self._stop_event.wait(RETENTION_CHECK_SECONDS):
            try:
                removed = self._manager.cleanup(self._retention_days)
            except Exception:  # noqa: BLE001 - 清理失败留到下一轮
                logger.exception("清理到期任务失败")
            else:
                logger.info("清理了 %s 条到期任务", removed)


def build_auth_dependency(config: AuthConfig) -> Callable:
    """按配置构造鉴权依赖。

    没配令牌变量名，或环境变量为空时不校验，仅限开发环境。

    Args:
        config: 鉴权配置。

    Returns:
        FastAPI 的依赖函数。
    """
    token = os.environ.get(config.token_env, "").strip() if config.token_env else ""
    if not token:

        async def allow() -> None:
            """未配置令牌，不校验。"""

        return allow

    async def require_token(
        authorization: str | None = Header(default=None),
        x_api_key: str | None = Header(default=None),
    ) -> None:
        """校验 Bearer 令牌或 API Key。

        Args:
            authorization: Authorization 请求头。
            x_api_key: X-API-Key 请求头。

        Raises:
            ApiError: 令牌缺失或不匹配（40101）。
        """
        if authorization == f"Bearer {token}" or x_api_key == token:
            return
        raise ApiError("认证失败：Token 缺失、无效或已过期", code=40101)

    return require_token
```

接着在 `gateway/app.py` 末尾追加：

```python


def create_app(
    config_path: str | Path | None = None,
    *,
    devices_dir: Path | None = None,
    start_background: bool = True,
) -> FastAPI:
    """装配网关应用。

    Args:
        config_path: 配置文件路径；为 None 时按 load_config 的默认规则找。
        devices_dir: 设备包根目录；为 None 时用仓库里的 devices/。
        start_background: 是否启动到期清理线程，测试里关掉。

    Returns:
        FastAPI 应用，state 上带 config、store、manager、loaded_devices。
    """
    config = load_config(config_path)
    store = _open_store(config.store.path)
    manager = TaskManager(store)
    loaded = build_devices(config, devices_dir or DEFAULT_DEVICES_DIR)
    recovered = manager.recover_after_restart()
    if recovered:
        logger.warning("上次运行遗留的 %s 个未结束任务已标为失败", recovered)
    manager.cleanup(config.store.retention_days)
    retention = RetentionRunner(manager, config.store.retention_days)
    if start_background:
        retention.start()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        """关闭时停掉清理线程与在跑的任务，并关账本。"""
        yield
        retention.stop()
        manager.shutdown()
        store.close()

    application = FastAPI(
        title="SpecLabOS Device Gateway",
        version=GATEWAY_VERSION,
        lifespan=lifespan,
    )
    application.add_exception_handler(ApiError, _api_error_handler)
    application.add_exception_handler(RequestValidationError, _validation_error_handler)
    require_token = build_auth_dependency(config.auth)
    for item in loaded:
        application.include_router(device_router(item.device, manager, require_token))

    @application.get("/api/v1/health")
    def health() -> dict:
        """存活检查，不需要鉴权，只返回状态与网关版本。"""
        return ok({"status": "ok", "version": GATEWAY_VERSION})

    @application.get("/api/v1/devices", dependencies=[Depends(require_token)])
    def list_devices() -> dict:
        """返回托管的设备清单，供平台发现设备。"""
        return ok({"items": [device_summary(item) for item in loaded]})

    application.state.config = config
    application.state.store = store
    application.state.manager = manager
    application.state.loaded_devices = loaded
    return application


def _open_store(store_path: str) -> TaskStore:
    """打开任务账本，文件路径的上级目录不存在时先建出来。

    Args:
        store_path: SQLite 文件路径，":memory:" 表示只用内存。

    Returns:
        任务账本。
    """
    if store_path != ":memory:":
        Path(store_path).resolve().parent.mkdir(parents=True, exist_ok=True)
    return TaskStore(store_path)


def _api_error_handler(_request: Request, exc: ApiError) -> JSONResponse:
    """把业务错误转成带 HTTP 状态码的标准包络。"""
    status_code = HTTP_STATUS_BY_CODE.get(exc.code, 400)
    return JSONResponse(status_code=status_code, content=error_body(exc.code, exc.message))


def _validation_error_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
    """请求参数不合法时按标准返回 40001，而不是框架默认的 422。"""
    first = exc.errors()[0] if exc.errors() else {}
    location = ".".join(str(part) for part in first.get("loc", ())) or "请求体"
    message = f"参数校验失败：{location} {first.get('msg', '不合法')}"
    return JSONResponse(status_code=400, content=error_body(40001, message))
```

新建 `device-gateway/main.py`：

```python
"""设备网关入口：读取配置并启动 HTTP 服务。

启动方式（配置文件路径可用环境变量 DEVICE_GATEWAY_CONFIG 指定）：
    cd device-gateway && conda run -n SpecLabOS python main.py
"""

import uvicorn

from gateway.app import create_app

app = create_app()


def main() -> None:
    """按配置文件里的监听地址启动网关。"""
    config = app.state.config
    uvicorn.run(app, host=config.server.host, port=config.server.port)


if __name__ == "__main__":
    main()
```

- [x] **Step 6: 运行测试，确认通过**

Run: `cd E:/github_project/SpecLabOS/device-gateway && conda run -n SpecLabOS python -m pytest -q`
Expected: `81 passed`（Task 1 的 19、Task 2 的 19、Task 3 的 17，加本任务的 26）。

- [x] **Step 7: 启动冒烟**

Run: `cd E:/github_project/SpecLabOS/device-gateway && conda run -n SpecLabOS python -c "from pathlib import Path; from tests.support import build_app; from fastapi.testclient import TestClient; import tempfile; app = build_app(Path(tempfile.mkdtemp())); print(TestClient(app).get('/api/v1/health').json()['data'])"`
Expected: 输出 `{'status': 'ok', 'version': '0.1.0'}`。

- [x] **Step 8: 提交**

```bash
cd E:/github_project/SpecLabOS
git add device-gateway
git commit -m "网关对外提供 SLS-PR-01 标准接口与设备清单" -m "- 每台设备一个标准入口：设备信息、设备状态、任务的下发、启动、停止、查询、结果与文件
- 网关级健康检查与设备清单；未实现的标准动作按标准返回 41001
- 令牌鉴权、业务错误与参数错误都走统一包络；启动时做重启恢复与到期清理"
```

### Task 5: Raman 设备包（试点）

**Files:**
- Create: `device-gateway/devices/raman/__init__.py`
- Create: `device-gateway/devices/raman/device.yaml`
- Create: `device-gateway/devices/raman/vendor.py`
- Create: `device-gateway/devices/raman/simulator.py`
- Create: `device-gateway/devices/raman/device.py`
- Create: `device-gateway/devices/raman/tests/__init__.py`
- Modify: `device-gateway/tests/support.py`
- Test: `device-gateway/devices/raman/tests/test_raman_device.py`

**Interfaces:**
- Consumes: Task 2 的 `Device`、`DeviceInstance`、`DeviceProfile`、`TaskContext`、`task_type`、`load_package`；Task 1 的 `DeviceError`、`DeviceUnreachable`、`now_text`；Task 3 的 `TaskManager`、`TaskStore`。
- Produces:
  - 设备包 `raman`：`RamanDevice`，任务类型 `capture`（参数 `req_id`、`capture`，都必填）、`camera_focus`（参数 `rt`、`rb`、`s`，都必填，数字）、`get_result`（参数 `req_id`，必填）。
  - `RamanClient(capture_base_url: str, result_base_url: str, timeout_seconds: float = 60.0)`：方法 `capture(req_id, capture) -> dict`、`camera_focus(rt, rb, s) -> dict`、`get_result(req_id) -> dict`、`probe() -> None`。
  - `RamanSimulator`：方法签名与 `RamanClient` 一致。
  - `tests.support.FakeVendorServer`：属性 `routes: dict[tuple[str, str], dict]`（每项可含 `status`、`json`、`text`、`delay`）、`requests: list[dict]`（每项含 `method`、`path`、`query`、`json`）、`base_url`；方法 `start() -> str`、`stop()`。

- [x] **Step 1: 加假的厂商 HTTP 服务**

把 `device-gateway/tests/support.py` 的顶部（从文件开头到 `TEMPLATE_DIR` 那一行，`def write_config` 之前）改成：

```python
"""测试辅助：写配置、复制模板包、装配应用、起假的厂商服务。"""

import json
import shutil
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import yaml
from fastapi import FastAPI

from gateway.app import create_app

ROOT_DIR = Path(__file__).resolve().parent.parent
TEMPLATE_DIR = ROOT_DIR / "devices" / "_template"
```

在文件末尾追加：

```python


class FakeVendorServer:
    """用标准库起的假厂商 HTTP 服务，按（方法，路径）返回预设响应。"""

    def __init__(self) -> None:
        """初始化为空的路由表与请求记录。"""
        self.routes: dict[tuple[str, str], dict] = {}
        self.requests: list[dict] = []
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        """服务地址，形如 http://127.0.0.1:端口。"""
        assert self._server is not None, "假厂商服务还没启动"
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    @property
    def port(self) -> int:
        """监听端口。"""
        assert self._server is not None, "假厂商服务还没启动"
        return int(self._server.server_address[1])

    def start(self) -> str:
        """在回环地址的空闲端口上启动服务。

        Returns:
            服务地址。
        """
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _VendorHandler)
        self._server.gateway_fake = self
        self._thread = threading.Thread(
            target=self._server.serve_forever, name="fake-vendor", daemon=True
        )
        self._thread.start()
        return self.base_url

    def stop(self) -> None:
        """关掉服务。"""
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None


class _VendorHandler(BaseHTTPRequestHandler):
    """假厂商服务的请求处理：查路由表，并记下每个请求。"""

    def do_GET(self) -> None:
        """处理 GET 请求。"""
        self._handle()

    def do_POST(self) -> None:
        """处理 POST 请求。"""
        self._handle()

    def log_message(self, format: str, *args) -> None:
        """不往测试输出里打访问日志。"""

    def _handle(self) -> None:
        """按路由表回应，没登记的路径返回 404。"""
        fake: FakeVendorServer = self.server.gateway_fake
        parsed = urlsplit(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            body = json.loads(raw) if raw else None
        except ValueError:
            body = None
        fake.requests.append(
            {
                "method": self.command,
                "path": parsed.path,
                "query": parse_qs(parsed.query),
                "json": body,
            }
        )
        route = fake.routes.get((self.command, parsed.path))
        if route is None:
            self._respond(404, json_body={"code": 404, "msg": f"没有这个接口：{self.path}"})
            return
        if route.get("delay"):
            time.sleep(route["delay"])
        self._respond(
            route.get("status", 200),
            json_body=route.get("json"),
            text=route.get("text"),
        )

    def _respond(self, status: int, json_body: dict | None = None, text: str | None = None) -> None:
        """写回响应。

        Args:
            status: HTTP 状态码。
            json_body: JSON 响应体。
            text: 文本响应体，优先于 json_body。
        """
        if text is not None:
            payload = text.encode("utf-8")
            media_type = "text/plain"
        else:
            payload = json.dumps(json_body or {}, ensure_ascii=False).encode("utf-8")
            media_type = "application/json"
        self.send_response(status)
        self.send_header("Content-Type", media_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)
```

- [x] **Step 2: 写失败的测试**

新建 `device-gateway/devices/raman/tests/test_raman_device.py`：

```python
"""Raman 设备包测试：用假的厂商 HTTP 服务验证请求与返回的映射。"""

import time
from pathlib import Path

import pytest

from gateway.device_base import DeviceInstance
from gateway.errors import DeviceUnreachable
from gateway.loader import load_package
from gateway.store import TaskStore
from gateway.tasks import TaskManager
from tests.support import FakeVendorServer

PACKAGE_DIR = Path(__file__).resolve().parent.parent
TERMINAL = ("COMPLETED", "FAILED", "CANCELED")


@pytest.fixture
def vendor():
    """起一个假的 Raman 厂商服务，用完关掉。"""
    server = FakeVendorServer()
    server.start()
    yield server
    server.stop()


def _device(capture_base_url: str, result_base_url: str, *, sim: bool = False):
    """构造一台 Raman 设备。

    Args:
        capture_base_url: 采集与对焦接口的基础地址。
        result_base_url: 结果查询接口的基础地址。
        sim: 是否用模拟实现。
    """
    spec = load_package(PACKAGE_DIR)
    instance = DeviceInstance(
        device_id="raman_2278",
        package="raman",
        sim=sim,
        timeout_seconds=5.0,
        endpoints={
            "capture_base_url": capture_base_url,
            "result_base_url": result_base_url,
        },
    )
    return spec.device_class(instance, spec.profile)


def _run(device, task_type: str, params: dict) -> tuple[dict, dict | None]:
    """执行一个任务到终态。

    Args:
        device: 设备。
        task_type: 任务类型。
        params: 任务参数。

    Returns:
        （任务对象，任务结果）；任务没有结果时第二项为 None。
    """
    manager = TaskManager(TaskStore(":memory:"))
    try:
        created = manager.create_task(
            device, {"task_type": task_type, "params": params, "auto_start": True}
        )
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            task = manager.get_task(device, created["task_id"])
            if task["status"] in TERMINAL:
                results = (
                    manager.get_results(device, task["task_id"])
                    if task["result_ready"]
                    else None
                )
                return task, results
            time.sleep(0.02)
        raise AssertionError("等待任务进入终态超时")
    finally:
        manager.shutdown()


def _closed_port() -> int:
    """起一个服务再关掉，拿到一个确定没人监听的端口。"""
    server = FakeVendorServer()
    server.start()
    port = server.port
    server.stop()
    return port


def test_device_info_lists_the_three_actions(vendor) -> None:
    """设备信息声明三种任务类型，类型与分类沿用迁移前的。"""
    device = _device(vendor.base_url, vendor.base_url)

    info = device.get_info()

    assert info["device_id"] == "raman_2278"
    assert info["vendor"] == "raman"
    assert info["model"] == "Raman"
    assert info["description"] == "拉曼光谱仪"
    assert [(item["task_type"], item["name"]) for item in info["task_types"]] == [
        ("camera_focus", "镜头对焦"),
        ("capture", "采集"),
        ("get_result", "查询任务结果"),
    ]
    capture = next(item for item in info["task_types"] if item["task_type"] == "capture")
    assert capture["params_schema"]["required"] == ["req_id", "capture"]


def test_capture_posts_request_id_and_body(vendor) -> None:
    """采集任务把 req_id 与 capture 原样 POST 给厂商，厂商响应原样作为结果。"""
    vendor.routes[("POST", "/raman/jy/capture")] = {
        "json": {"code": 0, "msg": "success", "req_id": "R-1"}
    }
    device = _device(vendor.base_url, vendor.base_url)

    task, results = _run(
        device, "capture", {"req_id": "R-1", "capture": {"explore_time": 5, "laser": 20}}
    )

    assert task["status"] == "COMPLETED"
    assert vendor.requests == [
        {
            "method": "POST",
            "path": "/raman/jy/capture",
            "query": {},
            "json": {"req_id": "R-1", "capture": {"explore_time": 5, "laser": 20}},
        }
    ]
    assert results["data"] == {"code": 0, "msg": "success", "req_id": "R-1"}
```

接着在 `device-gateway/devices/raman/tests/test_raman_device.py` 末尾追加：

```python


def test_camera_focus_posts_params_with_method_zero(vendor) -> None:
    """镜头对焦把三个参数连同固定的 method: 0 一起 POST 给厂商。"""
    vendor.routes[("POST", "/raman/jy/camera")] = {"json": {"code": 0, "msg": "focus ok"}}
    device = _device(vendor.base_url, vendor.base_url)

    task, results = _run(device, "camera_focus", {"rt": 8000, "rb": 5000, "s": 3})

    assert task["status"] == "COMPLETED"
    assert vendor.requests[0]["json"] == {"rt": 8000, "rb": 5000, "s": 3, "method": 0}
    assert results["data"] == {"code": 0, "msg": "focus ok"}


def test_get_result_queries_by_request_id(vendor) -> None:
    """查询结果按请求编号发 GET。"""
    vendor.routes[("GET", "/raman/jy/result")] = {
        "json": {"code": 0, "msg": "success", "data": {"status": "finished"}}
    }
    device = _device(vendor.base_url, vendor.base_url)

    task, results = _run(device, "get_result", {"req_id": "R-9"})

    assert task["status"] == "COMPLETED"
    assert vendor.requests[0]["method"] == "GET"
    assert vendor.requests[0]["path"] == "/raman/jy/result"
    assert vendor.requests[0]["query"] == {"req_id": ["R-9"]}
    assert results["data"]["data"] == {"status": "finished"}


def test_vendor_http_error_fails_the_task(vendor) -> None:
    """厂商接口返回 HTTP 错误时任务失败，原因里带上状态码与路径。"""
    vendor.routes[("POST", "/raman/jy/capture")] = {"status": 500, "json": {"msg": "内部错误"}}
    device = _device(vendor.base_url, vendor.base_url)

    task, results = _run(device, "capture", {"req_id": "R-2", "capture": {}})

    assert task["status"] == "FAILED"
    assert task["error"] == {
        "code": "E-DEVICE-01",
        "message": "设备接口返回错误：HTTP 500（/raman/jy/capture）",
    }
    assert results["status"] == "FAILED"
    assert results["data"] == {}


def test_unreachable_vendor_fails_the_task_as_unreachable(vendor) -> None:
    """厂商接口连不上时任务失败，错误码是 E-UNREACHABLE。"""
    closed = f"http://127.0.0.1:{_closed_port()}"
    device = _device(closed, closed)

    task, _ = _run(device, "capture", {"req_id": "R-3", "capture": {}})

    assert task["status"] == "FAILED"
    assert task["error"]["code"] == "E-UNREACHABLE"
    assert "设备接口不可达" in task["error"]["message"]


def test_non_json_response_is_returned_as_raw_text(vendor) -> None:
    """厂商返回的不是 JSON 时，结果里放原始文本，与迁移前一致。"""
    vendor.routes[("POST", "/raman/jy/capture")] = {"status": 200, "text": "accepted R-4"}
    device = _device(vendor.base_url, vendor.base_url)

    task, results = _run(device, "capture", {"req_id": "R-4", "capture": {}})

    assert task["status"] == "COMPLETED"
    assert results["data"] == {"raw_text": "accepted R-4"}


def test_status_is_idle_when_any_endpoint_reachable(vendor) -> None:
    """任一接口地址可达就算在线；都不可达时抛不可达，并且 1.5 秒内返回。"""
    closed = f"http://127.0.0.1:{_closed_port()}"

    assert _device(vendor.base_url, closed).get_status()["status"] == "IDLE"
    assert _device(closed, vendor.base_url).get_status()["status"] == "IDLE"

    started = time.monotonic()
    with pytest.raises(DeviceUnreachable):
        _device(closed, closed).get_status()
    assert time.monotonic() - started < 1.5


def test_simulator_finishes_tasks_without_vendor() -> None:
    """模拟模式下三个任务都成功，不需要任何厂商服务。"""
    device = _device("", "", sim=True)

    assert device.get_status()["status"] == "IDLE"
    cases = (
        ("capture", {"req_id": "R-5", "capture": {"laser": 20}}),
        ("camera_focus", {"rt": 8000, "rb": 5000, "s": 3}),
        ("get_result", {"req_id": "R-5"}),
    )
    for task_type, params in cases:
        task, results = _run(device, task_type, params)
        assert task["status"] == "COMPLETED", task_type
        assert results["data"]["data"]["sim"] is True


def test_missing_endpoint_is_rejected_unless_simulating() -> None:
    """不是模拟模式却缺少接口地址时，构造设备就报错，加载器会跳过这台设备。"""
    with pytest.raises(ValueError, match="缺少 endpoints.capture_base_url"):
        _device("", "")
```

- [x] **Step 3: 运行测试，确认失败**

Run: `cd E:/github_project/SpecLabOS/device-gateway && conda run -n SpecLabOS python -m pytest -q devices/raman`
Expected: FAIL，10 个用例都报 `PackageError: 设备包 raman 缺少 device.yaml`。

- [x] **Step 4: 实现设备包**

新建 `device-gateway/devices/raman/__init__.py`，内容只有一行文档字符串 `"""Raman 拉曼光谱仪设备包。"""`。新建 `device-gateway/devices/raman/tests/__init__.py`，内容只有一行文档字符串 `"""Raman 设备包的测试。"""`。

新建 `device-gateway/devices/raman/device.yaml`：

```yaml
# Raman 拉曼光谱仪的类型声明。vendor 是平台能力键的前缀（raman.task_create 等）。
device_type: RamanSpectrometer
vendor: raman
model: Raman
category: 拉曼光谱仪
description: 拉曼光谱仪
```

新建 `device-gateway/devices/raman/vendor.py`：

```python
"""Raman 厂商接口客户端，调用方式与迁移前平台内置模块里的一致。"""

import socket
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import urlsplit

import requests

from gateway.errors import DeviceError, DeviceUnreachable

CONNECT_TIMEOUT_SECONDS = 0.5
CAPTURE_PATH = "/raman/jy/capture"
CAMERA_PATH = "/raman/jy/camera"
RESULT_PATH = "/raman/jy/result"


class RamanClient:
    """Raman 厂商 HTTP 接口的客户端。"""

    def __init__(
        self,
        capture_base_url: str,
        result_base_url: str,
        timeout_seconds: float = 60.0,
    ) -> None:
        """初始化客户端。

        Args:
            capture_base_url: 采集与对焦接口的基础地址。
            result_base_url: 结果查询接口的基础地址。
            timeout_seconds: 单次调用的超时时间（秒）。
        """
        self._capture_base_url = capture_base_url.rstrip("/")
        self._result_base_url = result_base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds

    def capture(self, req_id: str, capture: Any) -> dict:
        """下发采集任务。

        Args:
            req_id: 请求编号。
            capture: 采集任务的 body 参数。

        Returns:
            厂商的 JSON 响应。
        """
        return self._request(
            "POST",
            f"{self._capture_base_url}{CAPTURE_PATH}",
            json_body={"req_id": req_id, "capture": capture},
            timeout=self._timeout_seconds,
        )

    def camera_focus(self, rt: Any, rb: Any, s: Any) -> dict:
        """执行镜头自动对焦。

        Args:
            rt: 上限。
            rb: 下限。
            s: 步长。

        Returns:
            厂商的 JSON 响应。
        """
        return self._request(
            "POST",
            f"{self._capture_base_url}{CAMERA_PATH}",
            json_body={"rt": rt, "rb": rb, "s": s, "method": 0},
            timeout=self._timeout_seconds,
        )

    def get_result(self, req_id: str) -> dict:
        """查询一次采集的状态或结果。

        Args:
            req_id: 请求编号。

        Returns:
            厂商的 JSON 响应。
        """
        return self._request(
            "GET",
            f"{self._result_base_url}{RESULT_PATH}",
            params={"req_id": req_id},
            timeout=self._timeout_seconds,
        )

    def probe(self) -> None:
        """对采集与结果两个地址做端口可达性探测，并行进行，总时长不超过 1 秒。

        任一可达即认为设备在线，与迁移前平台的探活口径一致。

        Raises:
            DeviceUnreachable: 两个地址都不可达。
        """
        urls = [url for url in (self._capture_base_url, self._result_base_url) if url]
        if not urls:
            raise DeviceUnreachable("设备接口不可达：未配置接口地址")
        with ThreadPoolExecutor(max_workers=len(urls)) as pool:
            reachable = list(
                pool.map(lambda url: self._port_open(url, CONNECT_TIMEOUT_SECONDS), urls)
            )
        if not any(reachable):
            raise DeviceUnreachable(f"设备接口不可达：{', '.join(urls)}")

    @staticmethod
    def _port_open(url: str, timeout: float) -> bool:
        """探测一个地址的端口是否可达。

        Args:
            url: 形如 http://主机:端口 或 主机:端口 的地址。
            timeout: 超时时间（秒）。

        Returns:
            可达时为 True。

        Raises:
            DeviceUnreachable: 地址不合法。
        """
        try:
            parts = urlsplit(url if "//" in url else f"//{url}", scheme="http")
            host = parts.hostname or "127.0.0.1"
            port = parts.port or (443 if parts.scheme == "https" else 80)
        except ValueError as exc:
            raise DeviceUnreachable(f"接口地址不合法：{url}") from exc
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            return False

    @staticmethod
    def _request(
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        timeout: float,
    ) -> dict:
        """调一次厂商接口。

        Args:
            method: HTTP 方法。
            url: 完整地址。
            params: 查询参数。
            json_body: 请求体。
            timeout: 超时时间（秒）。

        Returns:
            厂商的 JSON 响应；响应不是 JSON 对象时是 {"raw_text": 响应文本}。

        Raises:
            DeviceUnreachable: 连不上或超时。
            DeviceError: 厂商接口返回 HTTP 错误。
        """
        try:
            response = requests.request(
                method=method,
                url=url,
                json=json_body,
                params=params,
                timeout=timeout,
            )
        except requests.exceptions.Timeout as exc:
            raise DeviceUnreachable(f"设备接口响应超时：{url}") from exc
        except requests.exceptions.RequestException as exc:
            raise DeviceUnreachable(f"设备接口不可达：{url}") from exc
        if response.status_code >= 400:
            path = urlsplit(url).path
            raise DeviceError(f"设备接口返回错误：HTTP {response.status_code}（{path}）")
        try:
            data = response.json()
        except ValueError:
            data = None
        return data if isinstance(data, dict) else {"raw_text": response.text}
```

新建 `device-gateway/devices/raman/simulator.py`：

```python
"""Raman 设备的模拟实现，对外方法与 RamanClient 一致。"""

import threading

from gateway.envelope import now_text


class RamanSimulator:
    """Raman 的模拟后端：不连硬件，三个任务都返回成功。"""

    def __init__(self) -> None:
        """初始化模拟后端。"""
        self._lock = threading.Lock()
        self._captures: dict[str, dict] = {}

    def probe(self) -> None:
        """模拟设备总是可达。"""

    def capture(self, req_id: str, capture: dict) -> dict:
        """记下这次采集，返回受理成功。

        Args:
            req_id: 请求编号。
            capture: 采集任务参数。

        Returns:
            模拟的厂商响应。
        """
        with self._lock:
            self._captures[req_id] = dict(capture or {})
        return {"code": 0, "msg": "success", "data": {"req_id": req_id, "accepted": True, "sim": True}}

    def camera_focus(self, rt, rb, s) -> dict:
        """返回对焦成功。

        Args:
            rt: 上限。
            rb: 下限。
            s: 步长。

        Returns:
            模拟的厂商响应。
        """
        return {
            "code": 0,
            "msg": "success",
            "data": {"focused": True, "rt": rt, "rb": rb, "s": s, "sim": True},
        }

    def get_result(self, req_id: str) -> dict:
        """按请求编号返回采集状态。

        Args:
            req_id: 请求编号。

        Returns:
            模拟的厂商响应。
        """
        with self._lock:
            known = req_id in self._captures
        return {
            "code": 0,
            "msg": "success",
            "data": {
                "req_id": req_id,
                "status": "finished" if known else "not_found",
                "finished_at": now_text(),
                "sim": True,
            },
        }
```

新建 `device-gateway/devices/raman/device.py`：

```python
"""Raman 拉曼光谱仪设备包：现有三个动作各是一种瞬时任务。"""

from gateway.device_base import (
    Device,
    DeviceInstance,
    DeviceProfile,
    TaskContext,
    task_type,
)
from gateway.envelope import now_text

from .simulator import RamanSimulator
from .vendor import RamanClient

CAPTURE_SCHEMA = {
    "type": "object",
    "properties": {
        "req_id": {"type": "string", "description": "请求编号"},
        "capture": {"type": "object", "description": "采集任务 body 参数"},
    },
    "required": ["req_id", "capture"],
}
FOCUS_SCHEMA = {
    "type": "object",
    "properties": {
        "rt": {"type": "number", "description": "上限"},
        "rb": {"type": "number", "description": "下限"},
        "s": {"type": "number", "description": "步长"},
    },
    "required": ["rt", "rb", "s"],
}
GET_RESULT_SCHEMA = {
    "type": "object",
    "properties": {"req_id": {"type": "string", "description": "请求编号"}},
    "required": ["req_id"],
}


class RamanDevice(Device):
    """拉曼光谱仪：采集、镜头对焦、查询任务结果，都是调一次厂商接口就完成的瞬时任务。"""

    def __init__(self, instance: DeviceInstance, profile: DeviceProfile) -> None:
        """初始化 Raman 设备。

        Args:
            instance: 这台设备的实例配置，endpoints 里要有 capture_base_url 与 result_base_url。
            profile: 设备类型声明。

        Raises:
            ValueError: 不是模拟模式，却缺少接口地址。
        """
        super().__init__(instance, profile)
        self._client: RamanClient | RamanSimulator = (
            RamanSimulator() if instance.sim else self._build_client(instance)
        )

    def get_status(self) -> dict:
        """端口探测两个接口地址；任一可达为空闲，都不可达抛 DeviceUnreachable。

        Returns:
            设备状态对象。
        """
        self._client.probe()
        return {
            "device_id": self.device_id,
            "status": "IDLE",
            "current_task_id": None,
            "error": None,
            "components": [],
            "updated_at": now_text(),
        }

    @task_type("capture", name="采集", params_schema=CAPTURE_SCHEMA, description="下发采集任务，厂商响应原样作为结果")
    def capture(self, params: dict, task: TaskContext) -> dict:
        """下发采集任务。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商的 JSON 响应。
        """
        return self._client.capture(params["req_id"], params["capture"])

    @task_type("camera_focus", name="镜头对焦", params_schema=FOCUS_SCHEMA, description="执行镜头自动对焦")
    def camera_focus(self, params: dict, task: TaskContext) -> dict:
        """执行镜头自动对焦。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商的 JSON 响应。
        """
        return self._client.camera_focus(params["rt"], params["rb"], params["s"])

    @task_type("get_result", name="查询任务结果", params_schema=GET_RESULT_SCHEMA, description="查询一次采集的状态或结果")
    def get_result(self, params: dict, task: TaskContext) -> dict:
        """查询一次采集的状态或结果。

        Args:
            params: 任务参数。
            task: 任务上下文。

        Returns:
            厂商的 JSON 响应。
        """
        return self._client.get_result(params["req_id"])

    @staticmethod
    def _build_client(instance: DeviceInstance) -> RamanClient:
        """按实例配置构造厂商客户端。

        Args:
            instance: 这台设备的实例配置。

        Returns:
            厂商客户端。

        Raises:
            ValueError: 缺少接口地址。
        """
        capture_base_url = str(instance.endpoints.get("capture_base_url") or "").strip()
        result_base_url = str(instance.endpoints.get("result_base_url") or "").strip()
        if not capture_base_url or not result_base_url:
            raise ValueError(
                "Raman 实例缺少 endpoints.capture_base_url 或 endpoints.result_base_url"
            )
        return RamanClient(capture_base_url, result_base_url, instance.timeout_seconds)
```

- [x] **Step 5: 运行测试，确认通过**

Run: `cd E:/github_project/SpecLabOS/device-gateway && conda run -n SpecLabOS python -m pytest -q devices/raman`
Expected: `10 passed`。

Run: `cd E:/github_project/SpecLabOS/device-gateway && conda run -n SpecLabOS python -m pytest -q`
Expected: `91 passed`。

- [x] **Step 6: 提交**

```bash
cd E:/github_project/SpecLabOS
git add device-gateway
git commit -m "新增 Raman 拉曼光谱仪设备包" -m "- 采集、镜头对焦、查询任务结果三个瞬时任务，厂商调用方式与迁移前一致
- 设备状态沿用端口可达性探测，并行探测两个接口地址，总时长不超过 1 秒
- 自带模拟实现；用假的厂商 HTTP 服务验证请求与返回的映射"
```

### Task 6: 标准一致性测试

把 SLS-PR-01 第 6 章的 L0 自检清单写成一组用例，对每个设备包以模拟模式跑一遍。以后新增设备包，只要在 `TARGETS` 里加一行，它的模拟实现就自动过这套测试。

**Files:**
- Test: `device-gateway/tests/test_conformance.py`

**Interfaces:**
- Consumes: Task 4 的 `create_app`；Task 2 的 `load_package`；Task 1 的 `load_config` 路径规则；`tests.support` 的 `ROOT_DIR`、`TEMPLATE_DIR`、`write_config`。
- Produces: 无生产代码。`tests/test_conformance.py` 里的 `TARGETS` 是以后每台新设备包要登记的地方，每项是（包目录，实例配置的附加内容，用来验证下发的任务类型，任务参数）。

- [x] **Step 1: 写一致性测试**

新建 `device-gateway/tests/test_conformance.py`：

```python
"""标准一致性测试：把 SLS-PR-01 第 6 章的 L0 自检清单写成用例，对每个设备包跑一遍。

设备包都以模拟模式加载，不连硬件。新增设备包时在 TARGETS 里加一行即可。
"""

import shutil
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from gateway.app import create_app
from gateway.loader import load_package
from tests.support import ROOT_DIR, TEMPLATE_DIR, write_config

TERMINAL = ("COMPLETED", "FAILED", "CANCELED")
DEVICE_STATES = ("IDLE", "BUSY", "MAINTENANCE", "ERROR")
ENVELOPE_KEYS = {"code", "message", "data", "timestamp"}

# 包目录、实例配置的附加内容、用来验证下发的任务类型、任务参数
TARGETS = [
    pytest.param((TEMPLATE_DIR, {}, "measure", {"sample": "S-1"}), id="template"),
    pytest.param(
        (
            ROOT_DIR / "devices" / "raman",
            {},
            "capture",
            {"req_id": "R-1", "capture": {"explore_time": 5}},
        ),
        id="raman",
    ),
]


@pytest.fixture(params=TARGETS)
def conformance(request, tmp_path, monkeypatch):
    """按参数装配一个模拟模式的网关，并开启令牌鉴权。"""
    package_dir, instance_extra, task_type, params = request.param
    # 加载一次，包不合法时在这里就报出来
    load_package(Path(package_dir))
    devices_dir = tmp_path / "devices"
    shutil.copytree(package_dir, devices_dir / "pkg")
    monkeypatch.setenv("CONFORMANCE_TOKEN", "conformance-secret")
    config_file = write_config(
        tmp_path / "gateway.yaml",
        {"device-under-test": {"package": "pkg", "sim": True, **instance_extra}},
        token_env="CONFORMANCE_TOKEN",
    )
    app = create_app(config_file, devices_dir=devices_dir, start_background=False)
    yield SimpleNamespace(
        client=TestClient(app),
        auth={"Authorization": "Bearer conformance-secret"},
        prefix="/d/device-under-test/api/v1",
        task_type=task_type,
        params=params,
    )
    app.state.manager.shutdown(wait_seconds=0)


def _create(conformance, **extra):
    """按目标登记的任务类型下发一个任务，返回响应。"""
    payload = {
        "task_type": conformance.task_type,
        "params": conformance.params,
        "auto_start": True,
        **extra,
    }
    return conformance.client.post(
        f"{conformance.prefix}/tasks", json=payload, headers=conformance.auth
    )


def _wait_terminal(conformance, task_id: str) -> dict:
    """轮询到任务进入终态。"""
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        response = conformance.client.get(
            f"{conformance.prefix}/tasks/{task_id}", headers=conformance.auth
        )
        task = response.json()["data"]
        if task["status"] in TERMINAL:
            return task
        time.sleep(0.02)
    raise AssertionError("等待任务进入终态超时")


def _required_params(conformance) -> list[str]:
    """从设备信息里读出目标任务的必填参数。"""
    info = conformance.client.get(
        f"{conformance.prefix}/device/info", headers=conformance.auth
    ).json()["data"]
    spec = next(
        item for item in info["task_types"] if item["task_type"] == conformance.task_type
    )
    return list(spec["params_schema"].get("required") or [])


def test_device_info_is_complete(conformance) -> None:
    """设备信息带齐标准 4.1 节的字段，能力声明里只有网关实现的那四个。"""
    response = conformance.client.get(
        f"{conformance.prefix}/device/info", headers=conformance.auth
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["device_id"] == "device-under-test"
    for field in ("vendor", "model", "serial_number", "firmware_version"):
        assert data[field]
    assert data["api_version"] == "1.0"
    assert set(data["capabilities"]) <= {"task.create", "task.stop", "task.start", "task.list"}
    assert {"task.create", "task.stop"} <= set(data["capabilities"])
    assert data["support_callback"] is False
    assert data["support_queue"] is False
    assert data["task_types"]
    for task_type in data["task_types"]:
        assert task_type["task_type"] and task_type["name"]
        assert isinstance(task_type["params_schema"], dict)
    registered = [item["task_type"] for item in data["task_types"]]
    assert conformance.task_type in registered


def test_device_status_is_valid_and_quick(conformance) -> None:
    """设备状态接口响应带合法状态，并且在 1 秒内返回。"""
    started = time.monotonic()
    response = conformance.client.get(
        f"{conformance.prefix}/device/status", headers=conformance.auth
    )

    assert time.monotonic() - started < 1
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["status"] in DEVICE_STATES
    assert data["device_id"] == "device-under-test"
    assert "current_task_id" in data
    assert data["updated_at"]


def test_create_task_returns_task_and_rejects_bad_params(conformance) -> None:
    """合法下发返回任务对象；缺必填参数返回 40001 且说明可读。"""
    created = _create(conformance)
    assert created.status_code == 200
    task = created.json()["data"]
    assert task["task_id"].startswith("T-")
    assert task["task_type"] == conformance.task_type
    assert task["params"] == conformance.params
    for field in (
        "client_task_id",
        "status",
        "progress",
        "step",
        "eta",
        "error",
        "created_at",
        "started_at",
        "ended_at",
        "result_ready",
    ):
        assert field in task

    broken = conformance.client.post(
        f"{conformance.prefix}/tasks",
        json={"task_type": conformance.task_type, "params": {}},
        headers=conformance.auth,
    )
    assert broken.status_code == 400
    assert broken.json()["code"] == 40001
    expected = "任务参数不合法：缺少必填参数 " + ", ".join(_required_params(conformance))
    assert broken.json()["message"] == expected

    unknown = conformance.client.post(
        f"{conformance.prefix}/tasks",
        json={"task_type": "no-such-type", "params": {}},
        headers=conformance.auth,
    )
    assert unknown.status_code == 400
    assert unknown.json()["code"] == 40001


def test_create_task_is_idempotent_on_client_task_id(conformance) -> None:
    """同一幂等键重复提交返回同一个任务，不新建。"""
    first = _create(conformance, client_task_id="conformance-run-1").json()["data"]
    _wait_terminal(conformance, first["task_id"])
    second = _create(conformance, client_task_id="conformance-run-1").json()["data"]

    assert second["task_id"] == first["task_id"]
    listed = conformance.client.get(
        f"{conformance.prefix}/tasks", params={"task_type": conformance.task_type}, headers=conformance.auth
    ).json()["data"]
    assert listed["total"] == 1


def test_task_completes_and_results_follow_contract(conformance) -> None:
    """自动启动的任务进入终态；结果接口的结构符合标准 4.6 节。"""
    task_id = _create(conformance).json()["data"]["task_id"]

    task = _wait_terminal(conformance, task_id)
    assert task["status"] == "COMPLETED"
    assert task["result_ready"] is True
    assert task["progress"] == 100

    results = conformance.client.get(
        f"{conformance.prefix}/tasks/{task_id}/results", headers=conformance.auth
    )
    assert results.status_code == 200
    data = results.json()["data"]
    assert data["task_id"] == task_id
    assert data["status"] == "COMPLETED"
    assert isinstance(data["metrics"], list)
    assert isinstance(data["data"], dict)
    assert isinstance(data["file_ids"], list)


def test_stop_answers_within_3s_and_task_becomes_canceled(conformance) -> None:
    """停止接口 3 秒内响应，被停止的任务转为 CANCELED，不会再接受启动。"""
    task_id = _create(conformance, auto_start=False).json()["data"]["task_id"]

    started = time.monotonic()
    stopped = conformance.client.post(
        f"{conformance.prefix}/tasks/{task_id}/stop", headers=conformance.auth
    )
    assert time.monotonic() - started < 3
    assert stopped.status_code == 200
    task = _wait_terminal(conformance, task_id)
    assert task["status"] == "CANCELED"
    assert task["error"] and task["error"]["message"]

    restart = conformance.client.post(
        f"{conformance.prefix}/tasks/{task_id}/start", headers=conformance.auth
    )
    assert restart.status_code == 409
    assert restart.json()["code"] == 40901


@pytest.mark.parametrize(
    "method, path, status, code",
    [
        ("get", "/device/info", 200, 0),
        ("get", "/device/status", 200, 0),
        ("get", "/tasks", 200, 0),
        ("get", "/tasks/T-NOPE00000000", 404, 40401),
        ("post", "/tasks/T-NOPE00000000/start", 404, 40401),
        ("post", "/tasks/T-NOPE00000000/pause", 405, 41001),
        ("post", "/tasks/T-NOPE00000000/resume", 405, 41001),
        ("get", "/methods", 405, 41001),
    ],
)
def test_every_route_uses_the_envelope(conformance, method, path, status, code) -> None:
    """所有 JSON 接口都用统一包络，错误码符合标准 2.4 节。"""
    response = getattr(conformance.client, method)(
        f"{conformance.prefix}{path}", headers=conformance.auth
    )

    assert response.status_code == status
    body = response.json()
    assert ENVELOPE_KEYS <= set(body)
    assert body["code"] == code
    assert body["timestamp"]


def test_anonymous_requests_are_rejected(conformance) -> None:
    """开启令牌后，不带令牌的请求返回 40101。"""
    response = conformance.client.get(f"{conformance.prefix}/device/info")

    assert response.status_code == 401
    assert response.json()["code"] == 40101


def test_file_endpoints_exist(conformance) -> None:
    """文件列表接口存在，返回标准 2.6 节的分页结构。"""
    task_id = _create(conformance).json()["data"]["task_id"]
    _wait_terminal(conformance, task_id)

    response = conformance.client.get(
        f"{conformance.prefix}/tasks/{task_id}/files", headers=conformance.auth
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert {"items", "page", "page_size", "total"} <= set(data)
    for item in data["items"]:
        for field in ("file_id", "name", "format", "size", "created_at"):
            assert field in item


def test_devices_list_matches_device_info(conformance) -> None:
    """设备清单里的条目与设备自己的信息接口一致，入口路径可用。"""
    response = conformance.client.get("/api/v1/devices", headers=conformance.auth)

    assert response.status_code == 200
    items = response.json()["data"]["items"]
    assert [item["device_id"] for item in items] == ["device-under-test"]
    entry = items[0]
    assert entry["base_path"] == "/d/device-under-test"
    assert entry["vendor"] and entry["category"] and entry["device_type"]
    info = conformance.client.get(
        f"{conformance.prefix}/device/info", headers=conformance.auth
    ).json()["data"]
    assert entry["info"] == info
```

- [x] **Step 2: 运行，确认全部通过**

Run: `cd E:/github_project/SpecLabOS/device-gateway && conda run -n SpecLabOS python -m pytest -q tests/test_conformance.py`
Expected: `34 passed`（10 个用例函数，其中路由包络那条参数化成 8 个；两个目标各跑一遍，共 (9 + 8) × 2）。

Run: `cd E:/github_project/SpecLabOS/device-gateway && conda run -n SpecLabOS python -m pytest -q`
Expected: `125 passed`。

- [x] **Step 3: 确认这套测试有牙齿**

把 `TARGETS` 里 `raman` 那一项的任务参数临时改成 `{"req_id": "R-1"}`（去掉必填的 `capture`）。

Run: `cd E:/github_project/SpecLabOS/device-gateway && conda run -n SpecLabOS python -m pytest -q tests/test_conformance.py -k raman`
Expected: FAIL，`[raman]` 的用例因为下发时就缺必填参数而失败，其中 `test_create_task_returns_task_and_rejects_bad_params[raman]` 报 `assert 400 == 200`。

把参数改回 `{"req_id": "R-1", "capture": {"explore_time": 5}}`，再跑一遍，确认恢复通过。

- [x] **Step 4: 提交**

```bash
cd E:/github_project/SpecLabOS
git add device-gateway
git commit -m "新增标准一致性测试" -m "- 把 SLS-PR-01 第 6 章的 L0 自检清单写成用例，对每个设备包以模拟模式跑一遍
- 新增设备包时在 TARGETS 里登记一行即可自动过这套测试"
```

---

## 平台

### Task 7: 网关配置、设备排序值与共用的标准设备登记函数

**开始之前**：用 `git branch --show-current` 确认当前分支是 `feature/device-canvas-workflow`；标准适配器就在这条分支上，不需要等它合入。

**Files:**
- Modify: `backend/app/core/config.py`（`Settings` 之前加 `GatewaySettings`，`Settings` 里加 `gateway`）
- Modify: `backend/app/domain/device.py`（加 `display_order`）
- Modify: `backend/app/services/device_service.py`（`list_devices` 的排序）
- Create: `backend/app/adapters/standard_onboarding.py`
- Modify: `backend/app/device_integrations/__init__.py`（标准设备改走共用函数）
- Test: `backend/tests/test_gateway_config.py`、`backend/tests/test_standard_onboarding.py`

**Interfaces:**
- Consumes: `app.adapters.standard_api_config` 的 `DEFAULT_TIMEOUT_SECONDS`、`STANDARD_ADAPTER_TYPE`、`StandardDeviceSpec`、`register_standard_device`；`app.adapters.standard_capabilities` 的 `standard_capability_definitions`、`standard_capability_keys`。
- Produces:
  - `GatewaySettings`：字段 `url: str = ""`、`token_env: str = "DEVICE_GATEWAY_TOKEN"`、`sync_interval_seconds: int`（默认 60，最小 1）；`Settings.gateway`。
  - `DeviceResource.display_order: int | None = None`。
  - `DeviceService._display_order(device: DeviceResource) -> int`（静态方法，`list_devices` 用它排序）。
  - `app.adapters.standard_onboarding.onboard_standard_device(*, device_id: str, vendor: str, category: str, device_type: str = "", name: str = "", location: str = "", auth_type: str = "bearer", timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS, display_order: int | None = None, sim_mode: bool = True) -> None`。

- [x] **Step 1: 写失败的测试**

新建 `backend/tests/test_gateway_config.py`：

```python
"""设备网关配置与设备排序测试。"""

import pytest
from pydantic import ValidationError

from app.core.config import GatewaySettings, get_settings
from app.devices import load_builtin_devices
from app.devices.registry import register_device, unregister_device
from app.domain.device import DeviceResource
from app.services.device_service import DeviceService


def test_gateway_settings_have_safe_defaults() -> None:
    """没配网关时地址为空，发现功能关闭；令牌变量名与同步间隔有默认值。"""
    settings = GatewaySettings()

    assert settings.url == ""
    assert settings.token_env == "DEVICE_GATEWAY_TOKEN"
    assert settings.sync_interval_seconds == 60


def test_system_settings_expose_gateway_section() -> None:
    """系统配置里有 gateway 一节。"""
    assert isinstance(get_settings().gateway, GatewaySettings)


def test_gateway_sync_interval_must_be_positive() -> None:
    """同步间隔必须是正数。"""
    with pytest.raises(ValidationError):
        GatewaySettings(sync_interval_seconds=0)


def test_devices_sort_by_their_own_display_order_first() -> None:
    """带排序值的设备按它排；没有的才查内置顺序表，都不沾的排在最后。"""
    load_builtin_devices()
    middle = DeviceResource(
        device_id="gw_middle", name="网关设备", category="样例", display_order=3
    )
    unlisted = DeviceResource(device_id="gw_unlisted", name="未排序设备", category="样例")
    register_device(middle)
    register_device(unlisted)
    try:
        order = [device.device_id for device in DeviceService().list_devices()]
    finally:
        unregister_device("gw_middle")
        unregister_device("gw_unlisted")

    assert order.index("ir_2278") < order.index("gw_middle") < order.index("raman_2278")
    assert order.index("gw_unlisted") > order.index("micro_108")
```

新建 `backend/tests/test_standard_onboarding.py`：

```python
"""登记标准设备实例的共用函数测试。"""

from app.adapters.standard_api_config import (
    STANDARD_ADAPTER_TYPE,
    get_standard_device_spec,
    unregister_standard_device,
)
from app.adapters.standard_capabilities import standard_capability_keys
from app.adapters.standard_onboarding import onboard_standard_device
from app.devices.registry import unregister_capability, unregister_device
from app.services.device_service import DeviceService

DEVICE_ID = "onboarding-test-device"
VENDOR = "obdemo"


def _cleanup() -> None:
    """清掉本测试登记的设备、能力与接入信息。"""
    unregister_device(DEVICE_ID)
    for key in standard_capability_keys(VENDOR):
        unregister_capability(key)
    unregister_standard_device(DEVICE_ID)


def test_onboarding_registers_device_capabilities_and_spec() -> None:
    """一次调用把设备资源、标准能力与接入信息登记齐。"""
    try:
        onboard_standard_device(
            device_id=DEVICE_ID,
            vendor=VENDOR,
            category="光谱仪",
            device_type="DemoSpectrometer",
            name="示例光谱仪",
            location="A-101",
            display_order=7,
            timeout_seconds=12.0,
        )

        device = DeviceService().get_device(DEVICE_ID)
        assert device is not None
        assert device.adapter_type == STANDARD_ADAPTER_TYPE
        assert device.device_type == "DemoSpectrometer"
        assert device.name == "示例光谱仪"
        assert device.location == "A-101"
        assert device.display_order == 7
        assert device.sim_mode is True
        keys = standard_capability_keys(VENDOR)
        assert device.capabilities == keys
        assert [item.capability_key for item in DeviceService().list_actions(DEVICE_ID)] == keys
        spec = get_standard_device_spec(DEVICE_ID)
        assert spec.vendor == VENDOR
        assert spec.category == "光谱仪"
        assert spec.auth_type == "bearer"
        assert spec.timeout_seconds == 12.0
    finally:
        _cleanup()


def test_onboarding_replaces_previous_registration() -> None:
    """同一台设备重复登记时以最后一次为准，不留旧记录。"""
    try:
        onboard_standard_device(device_id=DEVICE_ID, vendor=VENDOR, category="光谱仪", display_order=1)
        onboard_standard_device(
            device_id=DEVICE_ID, vendor=VENDOR, category="光谱仪", display_order=9, name="新名字"
        )

        device = DeviceService().get_device(DEVICE_ID)
        assert device.display_order == 9
        assert device.name == "新名字"
    finally:
        _cleanup()


def test_onboarding_defaults_name_to_device_id() -> None:
    """没给显示名时用设备标识，没给类型时用分类。"""
    try:
        onboard_standard_device(device_id=DEVICE_ID, vendor=VENDOR, category="光谱仪")

        device = DeviceService().get_device(DEVICE_ID)
        assert device.name == DEVICE_ID
        assert device.device_type == "光谱仪"
        assert device.display_order is None
    finally:
        _cleanup()
```

- [x] **Step 2: 运行测试，确认失败**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest -q tests/test_gateway_config.py tests/test_standard_onboarding.py`
Expected: FAIL，报 `ImportError: cannot import name 'GatewaySettings'`。

- [x] **Step 3: 加配置与排序值**

打开 `backend/app/core/config.py`。在 `class Settings(BaseModel):` 之前插入：

```python
class GatewaySettings(BaseModel):
    """设备网关配置。"""

    # 网关地址；为空时设备发现关闭
    url: str = ""
    # 存放网关访问令牌的环境变量名
    token_env: str = "DEVICE_GATEWAY_TOKEN"
    sync_interval_seconds: int = Field(default=60, ge=1)
```

在 `Settings` 里，`devices: DeviceSettings = Field(default_factory=DeviceSettings)` 这一行的后面加一行：

```python
    gateway: GatewaySettings = Field(default_factory=GatewaySettings)
```

打开 `backend/app/domain/device.py`，在 `status_message: str = ""` 后面加两行：

```python
    # 设备列表里的排序值，越小越靠前；由设备网关给出的设备带这个值
    display_order: int | None = None
```

打开 `backend/app/services/device_service.py`，把 `list_devices` 末尾的 `return sorted(...)` 两行改成：

```python
        return sorted(devices, key=DeviceService._display_order)
```

并在 `DeviceService` 类的私有静态方法之前（`_format_updated_at` 的上面）加：

```python
    @staticmethod
    def _display_order(device: DeviceResource) -> int:
        """取设备的排序值。

        设备自带排序值时用它；没有的查内置顺序表；都不沾的排在最后。

        Args:
            device: 设备资源。

        Returns:
            排序值。
        """
        if device.display_order is not None:
            return device.display_order
        return DEVICE_DISPLAY_ORDER.get(device.device_id, 999)
```

- [x] **Step 4: 实现共用的登记函数**

新建 `backend/app/adapters/standard_onboarding.py`：

```python
"""登记一台标准接口设备实例：设备资源、标准能力与接入信息一次登记齐。"""

from app.adapters.standard_api_config import (
    DEFAULT_TIMEOUT_SECONDS,
    STANDARD_ADAPTER_TYPE,
    StandardDeviceSpec,
    register_standard_device,
)
from app.adapters.standard_capabilities import (
    standard_capability_definitions,
    standard_capability_keys,
)
from app.devices.registry import register_capability, register_device
from app.domain.device import DeviceResource


def onboard_standard_device(
    *,
    device_id: str,
    vendor: str,
    category: str,
    device_type: str = "",
    name: str = "",
    location: str = "",
    auth_type: str = "bearer",
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    display_order: int | None = None,
    sim_mode: bool = True,
) -> None:
    """登记一台标准接口设备实例。

    设备资源、该厂商的一组标准能力、接入信息一次登记齐。接口地址属于设备实例配置
    （devices.items），由调用方按自己的来源写入。

    Args:
        device_id: 设备标识。
        vendor: 厂商标识，作为能力键前缀。
        category: 设备分类。
        device_type: 设备类型；为空时用分类。
        name: 显示名；为空时用设备标识。
        location: 位置。
        auth_type: 认证方式，bearer 或 api_key。
        timeout_seconds: 调设备接口的超时时间（秒）。
        display_order: 设备列表里的排序值。
        sim_mode: 是否模拟设备。
    """
    register_device(
        DeviceResource(
            device_id=device_id,
            name=name or device_id,
            category=category,
            device_type=device_type or category,
            location=location,
            sim_mode=sim_mode,
            adapter_type=STANDARD_ADAPTER_TYPE,
            capabilities=standard_capability_keys(vendor),
            display_order=display_order,
        )
    )
    for capability in standard_capability_definitions(vendor, category):
        register_capability(capability)
    register_standard_device(
        StandardDeviceSpec(
            device_id=device_id,
            vendor=vendor,
            category=category,
            auth_type=auth_type,
            timeout_seconds=timeout_seconds,
        )
    )
```

- [x] **Step 5: 让配置文件加载走共用函数**

打开 `backend/app/device_integrations/__init__.py`。把导入块里这两段：

```python
from app.adapters.standard_api_config import (
    DEFAULT_TIMEOUT_SECONDS,
    STANDARD_ADAPTER_TYPE,
    StandardDeviceSpec,
    register_standard_device,
)
from app.adapters.standard_capabilities import (
    standard_capability_definitions,
    standard_capability_keys,
)
```

换成：

```python
from app.adapters.standard_api_config import (
    DEFAULT_TIMEOUT_SECONDS,
    STANDARD_ADAPTER_TYPE,
)
from app.adapters.standard_onboarding import onboard_standard_device
```

把 `from app.devices.registry import register_capability, register_device` 改成 `from app.devices.registry import register_device`。

把 `_load_integration_config` 里从注释"标准设备的能力键是"开始到函数末尾的部分，整体换成：

```python
    for device_id, instance_config in instances.items():
        if not isinstance(instance_config, dict):
            continue
        if is_standard:
            # 标准设备的厂商调用不在平台里，只登记设备、标准能力与接入信息
            onboard_standard_device(
                device_id=str(device_id),
                vendor=vendor,
                category=str(instance_config.get("category") or category),
                device_type=str(instance_config.get("device_type") or device_type),
                name=str(instance_config.get("name") or ""),
                location=str(instance_config.get("location") or ""),
                auth_type=str(instance_config.get("auth_type") or "bearer"),
                timeout_seconds=float(
                    instance_config.get("timeout_seconds") or DEFAULT_TIMEOUT_SECONDS
                ),
                sim_mode=bool(instance_config.get("sim_mode", True)),
            )
        else:
            register_device(_build_device_resource(
                str(device_id),
                instance_config,
                device_type,
                category,
                adapter_type,
                capabilities,
            ))
        _register_instance_settings(str(device_id), instance_config)
```

`_load_integration_config` 的文档字符串里"并按 vendor 自动登记一组标准能力"保持不变。

- [x] **Step 6: 运行测试，确认通过**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest -q`
Expected: `313 passed`（基线 306 加本任务的 7 个；`test_standard_api_config.py`、`test_device_catalog.py` 里走配置加载的用例照常通过）。

- [x] **Step 7: 提交**

```bash
cd E:/github_project/SpecLabOS
git add backend/app backend/tests/test_gateway_config.py backend/tests/test_standard_onboarding.py
git commit -m "平台侧为设备网关做准备：网关配置、设备排序值与共用的标准设备登记函数" -m "- 系统配置新增 gateway 一节：地址、令牌变量名、同步间隔；地址为空时行为与现在一致
- 设备资源带可选的排序值，设备列表排序优先用它
- 登记标准设备实例的逻辑抽成共用函数，配置文件加载与后面的网关同步都调它"
```

### Task 8: 网关同步服务与后台线程

**Files:**
- Create: `backend/app/services/gateway_sync_service.py`
- Create: `backend/app/runners/gateway_sync_runner.py`
- Modify: `backend/app/runtime.py`（加两个装配函数）
- Modify: `backend/app/api/app_factory.py`（启动与停止同步线程）
- Modify: `backend/tests/conftest.py`（测试默认关闭网关发现）
- Test: `backend/tests/test_gateway_sync.py`

**Interfaces:**
- Consumes: Task 7 的 `onboard_standard_device`、`GatewaySettings`、`DeviceResource.display_order`；`app.adapters.standard_api_config` 的 `unregister_standard_device`；`app.adapters.standard_capabilities.standard_capability_keys`；`app.devices.registry` 的 `list_devices`、`unregister_capability`、`unregister_device`；`app.core.config.DeviceItemSettings`；`app.runtime.ensure_device_registry_loaded`；`app.services.device_service.DeviceService`。
- Produces:
  - `gateway_sync_service`：`GATEWAY_TIMEOUT_SECONDS`（值是 5.0）、`GatewayUnreachable(Exception)`、`fetch_gateway_devices(settings: GatewaySettings) -> list[dict]`、`GatewaySyncService(fetcher: Callable[[GatewaySettings], list[dict]] | None = None)`。
  - `GatewaySyncService` 的方法：`sync() -> dict`（返回 `{"skipped": "未配置设备网关"}`、`{"error": "…"}` 或 `{"synced": [设备标识], "removed": [设备标识]}`）、`gateway_device_ids() -> set[str]`。
  - `gateway_sync_runner`：`GatewaySyncRunner(service: GatewaySyncService)`，方法 `start()`、`stop()`。
  - `app.runtime`：`get_gateway_sync_service() -> GatewaySyncService`、`get_gateway_sync_runner() -> GatewaySyncRunner`。

- [x] **Step 1: 写失败的测试**

新建 `backend/tests/test_gateway_sync.py`：

```python
"""设备网关发现同步测试。"""

import time
from types import SimpleNamespace

import pytest
import requests

from app.adapters.standard_api_config import (
    get_standard_device_spec,
)
from app.adapters.standard_capabilities import standard_capability_keys
from app.core.config import get_settings
from app.devices import load_builtin_devices
from app.devices.registry import get_device, register_device
from app.runners.gateway_sync_runner import GatewaySyncRunner
from app.services import gateway_sync_service as sync_module
from app.services.device_service import DeviceService
from app.services.gateway_sync_service import GatewaySyncService, GatewayUnreachable

GATEWAY = "http://127.0.0.1:8030"
VENDOR = "gwdemo"
CATEGORY = "网关样例设备"


class FakeGateway:
    """假的网关清单来源：测试随时改 items，或让它不可达。"""

    def __init__(self, items: list | None = None) -> None:
        """初始化清单。"""
        self.items = list(items or [])
        self.down = False
        self.calls = 0

    def __call__(self, settings):
        """被同步服务调用时返回清单，或抛不可达。"""
        self.calls += 1
        if self.down:
            raise GatewayUnreachable("设备网关不可达：连接被拒绝")
        return list(self.items)


class FakeResponse:
    """假的 HTTP 响应。"""

    def __init__(self, payload=None, status_code: int = 200) -> None:
        """初始化响应。"""
        self.payload = payload
        self.status_code = status_code

    def raise_for_status(self) -> None:
        """状态码是错误时抛异常，与 requests 的行为一致。"""
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"{self.status_code} Error")

    def json(self):
        """返回预设的响应体。"""
        if self.payload is None:
            raise ValueError("响应不是 JSON")
        return self.payload


def _entry(device_id: str, **extra) -> dict:
    """构造一条设备清单条目。"""
    return {
        "device_id": device_id,
        "device_type": "GatewayDemo",
        "vendor": VENDOR,
        "model": "Demo",
        "name": f"网关设备 {device_id}",
        "location": "A-100",
        "category": CATEGORY,
        "description": "网关样例设备",
        "sim": True,
        "display_order": 3,
        "status_timeout_seconds": 2,
        "base_path": f"/d/{device_id}",
        "info": {"capabilities": ["task.create"], "task_types": []},
        **extra,
    }


@pytest.fixture
def harness(monkeypatch):
    """提供配置了网关地址的同步服务；用完让它注销掉注册过的所有设备。"""
    load_builtin_devices()
    monkeypatch.setattr(get_settings().gateway, "url", GATEWAY)
    monkeypatch.setattr(get_settings().gateway, "token_env", "DEVICE_GATEWAY_TOKEN")
    monkeypatch.setenv("DEVICE_GATEWAY_TOKEN", "secret-token")
    fake = FakeGateway()
    service = GatewaySyncService(fetcher=fake)
    yield SimpleNamespace(fake=fake, service=service)
    fake.down = False
    fake.items = []
    service.sync()


def test_sync_registers_gateway_devices_as_standard_devices(harness) -> None:
    """清单里的设备被注册成标准接口设备，接口地址指向网关上它的入口。"""
    harness.fake.items = [_entry("gw-demo-01")]

    result = harness.service.sync()

    assert result == {"synced": ["gw-demo-01"], "removed": []}
    device = get_device("gw-demo-01")
    assert device is not None
    assert device.adapter_type == "standard_api"
    assert device.name == "网关设备 gw-demo-01"
    assert device.device_type == "GatewayDemo"
    assert device.category == CATEGORY
    assert device.location == "A-100"
    assert device.display_order == 3
    assert device.sim_mode is True
    item = get_settings().devices.items["gw-demo-01"]
    assert item.endpoints == {
        "base_url": "http://127.0.0.1:8030/d/gw-demo-01",
        "auth_token_env": "DEVICE_GATEWAY_TOKEN",
    }
    assert item.status_timeout_seconds == 2.0


def test_sync_registers_standard_capabilities_and_access_info(harness) -> None:
    """设备的动作是该厂商的一组标准能力，接入信息里的厂商与之对应。"""
    harness.fake.items = [_entry("gw-demo-01")]

    harness.service.sync()

    keys = standard_capability_keys(VENDOR)
    assert get_device("gw-demo-01").capabilities == keys
    actions = DeviceService().list_actions("gw-demo-01")
    assert [item.capability_key for item in actions] == keys
    spec = get_standard_device_spec("gw-demo-01")
    assert spec.vendor == VENDOR
    assert spec.category == CATEGORY
    assert harness.service.gateway_device_ids() == {"gw-demo-01"}


def test_sync_is_skipped_without_gateway_url(monkeypatch) -> None:
    """没配网关地址时不同步，也不去调网关。"""
    monkeypatch.setattr(get_settings().gateway, "url", "")
    fake = FakeGateway([_entry("gw-demo-01")])

    result = GatewaySyncService(fetcher=fake).sync()

    assert result == {"skipped": "未配置设备网关"}
    assert fake.calls == 0
    assert get_device("gw-demo-01") is None


def test_unreachable_gateway_keeps_previous_devices(harness) -> None:
    """网关不可达时同步报错，但保留上一次注册的设备。"""
    harness.fake.items = [_entry("gw-demo-01")]
    assert harness.service.sync()["synced"] == ["gw-demo-01"]
    harness.fake.down = True

    result = harness.service.sync()

    assert result["error"].startswith("设备网关不可达")
    assert get_device("gw-demo-01") is not None
    assert harness.service.gateway_device_ids() == {"gw-demo-01"}


def test_sync_updates_changed_devices_and_removes_vanished(harness) -> None:
    """条目变了会重新注册；清单里消失的设备被注销。"""
    harness.fake.items = [_entry("gw-demo-01"), _entry("gw-demo-02", display_order=5)]
    first = harness.service.sync()
    assert sorted(first["synced"]) == ["gw-demo-01", "gw-demo-02"]

    harness.fake.items = [_entry("gw-demo-02", display_order=6)]
    second = harness.service.sync()

    assert second == {"synced": ["gw-demo-02"], "removed": ["gw-demo-01"]}
    assert get_device("gw-demo-01") is None
    assert get_standard_device_spec("gw-demo-01") is None
    assert "gw-demo-01" not in get_settings().devices.items
    assert get_device("gw-demo-02").display_order == 6
    assert harness.service.gateway_device_ids() == {"gw-demo-02"}
```

接着在 `backend/tests/test_gateway_sync.py` 末尾追加：

```python


def test_unchanged_devices_are_not_registered_again(harness) -> None:
    """条目没变时不重复注册。"""
    harness.fake.items = [_entry("gw-demo-01")]
    harness.service.sync()

    assert harness.service.sync() == {"synced": [], "removed": []}
    assert harness.fake.calls == 2


def test_sync_skips_malformed_entries_and_registers_the_rest(harness, caplog) -> None:
    """缺必需字段的条目被跳过并记日志，其余设备照常注册，同步不崩。"""
    harness.fake.items = [
        _entry("gw-demo-01"),
        {"device_id": "broken-no-vendor", "category": CATEGORY, "base_path": "/d/x"},
        {"vendor": VENDOR, "category": CATEGORY, "base_path": "/d/x"},
        "根本不是对象",
    ]

    with caplog.at_level("ERROR"):
        result = harness.service.sync()

    assert result == {"synced": ["gw-demo-01"], "removed": []}
    assert get_device("broken-no-vendor") is None
    assert "broken-no-vendor" in caplog.text
    assert "缺少必需字段" in caplog.text
    assert "不是对象" in caplog.text


def test_removing_one_device_keeps_capabilities_shared_by_vendor(harness) -> None:
    """同厂商的两台设备共用一组能力键：注销其中一台，另一台的动作还在。"""
    harness.fake.items = [_entry("gw-demo-01"), _entry("gw-demo-02")]
    harness.service.sync()

    harness.fake.items = [_entry("gw-demo-02")]
    harness.service.sync()

    assert get_device("gw-demo-01") is None
    actions = DeviceService().list_actions("gw-demo-02")
    assert [item.capability_key for item in actions] == standard_capability_keys(VENDOR)


def test_gateway_device_overrides_builtin_device_with_same_id(harness, caplog) -> None:
    """网关设备与内置设备标识相同时采用网关的并记警告；测试结束后把内置设备放回去。"""
    builtin = get_device("lcms_2278")
    assert builtin is not None
    saved_item = get_settings().devices.items.get("lcms_2278")
    try:
        with caplog.at_level("WARNING"):
            harness.fake.items = [_entry("lcms_2278")]
            assert harness.service.sync()["synced"] == ["lcms_2278"]

        assert get_device("lcms_2278").adapter_type == "standard_api"
        assert "lcms_2278" in caplog.text
        assert "同时存在于内置模块与设备网关" in caplog.text
    finally:
        harness.fake.items = []
        harness.service.sync()
        register_device(builtin)
        if saved_item is None:
            get_settings().devices.items.pop("lcms_2278", None)
        else:
            get_settings().devices.items["lcms_2278"] = saved_item


def test_fetch_sends_token_and_reads_envelope(monkeypatch) -> None:
    """拉清单时带上 Bearer 令牌，从包络的 data.items 里取清单，丢掉不是对象的条目。"""
    calls = []

    def fake_get(url, **kwargs):
        """记下请求并返回一条清单。"""
        calls.append((url, kwargs))
        return FakeResponse(
            {"code": 0, "message": "ok", "data": {"items": [_entry("gw-demo-01"), "junk"]}}
        )

    monkeypatch.setattr(get_settings().gateway, "url", GATEWAY)
    monkeypatch.setattr(sync_module.requests, "get", fake_get)
    monkeypatch.setenv("DEVICE_GATEWAY_TOKEN", "secret-token")

    items = sync_module.fetch_gateway_devices(get_settings().gateway)

    assert items == [_entry("gw-demo-01")]
    url, kwargs = calls[0]
    assert url == "http://127.0.0.1:8030/api/v1/devices"
    assert kwargs["headers"] == {"Authorization": "Bearer secret-token"}
    assert kwargs["timeout"] == 5.0


def test_fetch_reports_auth_failure_and_unreachable(monkeypatch) -> None:
    """网关返回 401 提示检查令牌；连不上提示不可达；返回不是清单提示格式错误。"""
    settings = get_settings().gateway
    monkeypatch.setattr(get_settings().gateway, "url", GATEWAY)

    monkeypatch.setattr(
        sync_module.requests, "get", lambda url, **kwargs: FakeResponse(status_code=401)
    )
    with pytest.raises(GatewayUnreachable, match="认证失败"):
        sync_module.fetch_gateway_devices(settings)

    def refuse(url, **kwargs):
        """模拟连接被拒绝。"""
        raise requests.exceptions.ConnectionError("refused")

    monkeypatch.setattr(sync_module.requests, "get", refuse)
    with pytest.raises(GatewayUnreachable, match="不可达"):
        sync_module.fetch_gateway_devices(settings)

    monkeypatch.setattr(
        sync_module.requests,
        "get",
        lambda url, **kwargs: FakeResponse({"code": 0, "data": {"items": "不是清单"}}),
    )
    with pytest.raises(GatewayUnreachable, match="格式不正确"):
        sync_module.fetch_gateway_devices(settings)


def test_runner_syncs_at_start_and_stops() -> None:
    """同步线程启动后立刻同步一次，并能正常停止。"""
    fake = FakeGateway([_entry("gw-runner-01")])
    service = GatewaySyncService(fetcher=fake)
    runner = GatewaySyncRunner(service)
    saved_url = get_settings().gateway.url
    get_settings().gateway.url = GATEWAY
    try:
        runner.start()
        deadline = time.monotonic() + 5
        while fake.calls == 0 and time.monotonic() < deadline:
            time.sleep(0.02)
        assert fake.calls >= 1
        assert get_device("gw-runner-01") is not None
    finally:
        runner.stop()
        fake.items = []
        service.sync()
        get_settings().gateway.url = saved_url
```

- [x] **Step 2: 运行测试，确认失败**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest -q tests/test_gateway_sync.py`
Expected: FAIL，报 `ModuleNotFoundError: No module named 'app.services.gateway_sync_service'`。

- [x] **Step 3: 实现同步服务**

新建 `backend/app/services/gateway_sync_service.py`：

```python
"""设备发现：从设备网关拉取托管设备清单，并注册进平台。"""

import logging
import os
from typing import Any, Callable

import requests

from app.adapters.standard_api_config import unregister_standard_device
from app.adapters.standard_capabilities import standard_capability_keys
from app.adapters.standard_onboarding import onboard_standard_device
from app.core.config import DeviceItemSettings, GatewaySettings, get_settings
from app.devices.registry import (
    get_device,
    list_devices,
    unregister_capability,
    unregister_device,
)

logger = logging.getLogger(__name__)

GATEWAY_TIMEOUT_SECONDS = 5.0
# 设备清单条目必须带的字段
REQUIRED_FIELDS = ("device_id", "vendor", "category", "base_path")


class GatewayUnreachable(Exception):
    """设备网关不可达、鉴权失败，或返回的内容不合法。"""


def fetch_gateway_devices(settings: GatewaySettings) -> list[dict]:
    """向设备网关拉取托管设备清单。

    Args:
        settings: 网关配置。

    Returns:
        清单里的条目，每项是一个字典。

    Raises:
        GatewayUnreachable: 连不上、鉴权失败，或返回的内容不是清单。
    """
    token = os.environ.get(settings.token_env, "").strip() if settings.token_env else ""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    url = f"{settings.url.rstrip('/')}/api/v1/devices"
    try:
        response = requests.get(url, headers=headers, timeout=GATEWAY_TIMEOUT_SECONDS)
        response.raise_for_status()
        payload = response.json()
    except requests.exceptions.HTTPError as exc:
        status = getattr(getattr(exc, "response", None), "status_code", 0)
        if status in (401, 403):
            raise GatewayUnreachable("设备网关认证失败，请检查令牌") from exc
        raise GatewayUnreachable(f"设备网关不可达：HTTP {status}") from exc
    except requests.exceptions.RequestException as exc:
        raise GatewayUnreachable(f"设备网关不可达：{exc}") from exc
    except ValueError as exc:
        raise GatewayUnreachable("设备网关返回的不是 JSON") from exc
    data = payload.get("data") if isinstance(payload, dict) else None
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise GatewayUnreachable("设备网关返回的清单格式不正确")
    return [item for item in items if isinstance(item, dict)]
```

接着在 `backend/app/services/gateway_sync_service.py` 末尾追加：

```python


class GatewaySyncService:
    """从设备网关发现设备：增量注册、更新与注销。"""

    def __init__(
        self, fetcher: Callable[[GatewaySettings], list[dict]] | None = None
    ) -> None:
        """初始化同步服务。

        Args:
            fetcher: 拉取清单的函数，入参是网关配置；测试时可替换。
        """
        self._fetcher = fetcher or fetch_gateway_devices
        # 上一次同步到的清单：设备标识 → 条目
        self._snapshot: dict[str, dict[str, Any]] = {}

    def sync(self) -> dict[str, Any]:
        """同步一次。

        没配网关地址时什么都不做；网关不可达时保留上一次的清单。

        Returns:
            {"skipped": 原因}、{"error": 原因}，或 {"synced": [...], "removed": [...]}。
        """
        # 延迟导入：装配模块会导入本模块，放在顶层会循环引用
        from app.runtime import ensure_device_registry_loaded

        settings = get_settings()
        if not settings.gateway.url:
            return {"skipped": "未配置设备网关"}
        ensure_device_registry_loaded()
        try:
            items = self._fetcher(settings.gateway)
        except GatewayUnreachable as exc:
            logger.warning("设备网关同步失败，保留上一次的设备清单：%s", exc)
            return {"error": str(exc)}
        return self._apply(settings.gateway, items)

    def gateway_device_ids(self) -> set[str]:
        """返回当前由网关注册的设备标识。

        Returns:
            设备标识集合。
        """
        return set(self._snapshot)

    def _apply(
        self, settings: GatewaySettings, items: list[dict]
    ) -> dict[str, list[str]]:
        """把清单与上一次的比较：注册新增与变化的，注销消失的。

        Args:
            settings: 网关配置。
            items: 网关返回的清单。

        Returns:
            {"synced": [...], "removed": [...]}。
        """
        desired: dict[str, dict[str, Any]] = {}
        for item in items:
            if not isinstance(item, dict):
                logger.error("设备网关清单里有一条不是对象，已跳过：%r", item)
                continue
            missing = [
                field for field in REQUIRED_FIELDS if not str(item.get(field) or "").strip()
            ]
            if missing:
                logger.error(
                    "设备网关清单里有一条缺少必需字段（%s），已跳过：%s",
                    ", ".join(missing),
                    item.get("device_id") or item,
                )
                continue
            desired[str(item["device_id"]).strip()] = item
        synced: list[str] = []
        removed: list[str] = []
        for device_id, item in desired.items():
            if item != self._snapshot.get(device_id):
                self._register(settings, item)
                synced.append(device_id)
        for device_id, previous in self._snapshot.items():
            if device_id not in desired:
                self._unregister(device_id, str(previous.get("vendor") or ""))
                removed.append(device_id)
        self._snapshot = desired
        return {"synced": synced, "removed": removed}

    def _register(self, settings: GatewaySettings, item: dict[str, Any]) -> None:
        """把清单里的一条注册成标准接口设备，并把接口地址指向网关。

        Args:
            settings: 网关配置。
            item: 清单条目。
        """
        device_id = str(item["device_id"]).strip()
        if device_id not in self._snapshot and get_device(device_id) is not None:
            logger.warning("设备 %s 同时存在于内置模块与设备网关，已采用网关的", device_id)
        onboard_standard_device(
            device_id=device_id,
            vendor=str(item["vendor"]).strip(),
            category=str(item["category"]).strip(),
            device_type=str(item.get("device_type") or ""),
            name=str(item.get("name") or ""),
            location=str(item.get("location") or ""),
            display_order=_to_int(item.get("display_order")),
            sim_mode=bool(item.get("sim")),
        )
        base_path = str(item["base_path"]).strip()
        if not base_path.startswith("/"):
            base_path = f"/{base_path}"
        get_settings().devices.items[device_id] = DeviceItemSettings(
            enabled=None,
            endpoints={
                "base_url": f"{settings.url.rstrip('/')}{base_path}",
                "auth_token_env": settings.token_env,
            },
            status_timeout_seconds=_to_float(item.get("status_timeout_seconds")),
        )

    def _unregister(self, device_id: str, vendor: str) -> None:
        """注销一台由网关注册的设备。

        能力键按厂商共用，别的设备还在用时不注销。

        Args:
            device_id: 设备标识。
            vendor: 厂商标识。
        """
        unregister_device(device_id)
        unregister_standard_device(device_id)
        get_settings().devices.items.pop(device_id, None)
        keys = set(standard_capability_keys(vendor))
        in_use = any(
            keys.intersection(device.capabilities) for device in list_devices()
        )
        if not in_use:
            for key in keys:
                unregister_capability(key)


def _to_int(value: Any) -> int | None:
    """把清单里的值转成整数。

    Args:
        value: 清单里的值。

    Returns:
        整数；不是数字时为 None。
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


def _to_float(value: Any) -> float | None:
    """把清单里的值转成浮点数。

    Args:
        value: 清单里的值。

    Returns:
        浮点数；不是数字时为 None。
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)
```

- [x] **Step 4: 实现同步线程并接进应用**

新建 `backend/app/runners/gateway_sync_runner.py`：

```python
"""设备网关同步线程：启动后立刻同步一次，之后按固定间隔同步。"""

import logging
from threading import Event, Thread

from app.core.config import get_settings
from app.services.gateway_sync_service import GatewaySyncService

logger = logging.getLogger(__name__)

MIN_SYNC_INTERVAL_SECONDS = 5


class GatewaySyncRunner:
    """周期调用同步服务。同步失败只记日志，由下一轮重试。"""

    def __init__(self, service: GatewaySyncService) -> None:
        """初始化同步线程。

        Args:
            service: 设备网关同步服务。
        """
        self._service = service
        self._stop_event = Event()
        self._thread: Thread | None = None

    def start(self) -> None:
        """启动后台同步线程。"""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = Thread(
            target=self._loop,
            name="gateway-sync",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        """停止后台同步线程。"""
        self._stop_event.set()
        thread = self._thread
        self._thread = None
        if thread is not None and thread.is_alive():
            thread.join(timeout=2)

    def _loop(self) -> None:
        """启动后立刻同步一次，之后按固定间隔同步。"""
        interval = max(
            get_settings().gateway.sync_interval_seconds,
            MIN_SYNC_INTERVAL_SECONDS,
        )
        while not self._stop_event.is_set():
            try:
                self._service.sync()
            except Exception:  # noqa: BLE001 - 同步出错不能让线程退出
                logger.exception("设备网关同步异常")
            self._stop_event.wait(interval)
```

打开 `backend/app/runtime.py`。在导入块里，`from app.runners.device_lock_manager import DeviceLockManager` 的上面加一行：

```python
from app.runners.gateway_sync_runner import GatewaySyncRunner
```

在 `from app.services.event_bus import EventBus` 的下面加一行：

```python
from app.services.gateway_sync_service import GatewaySyncService
```

在 `get_smartaccess_node_sweeper` 函数的后面加两个装配函数：

```python


@lru_cache(maxsize=1)
def get_gateway_sync_service() -> GatewaySyncService:
    """构建并缓存设备网关同步服务。"""
    return GatewaySyncService()


@lru_cache(maxsize=1)
def get_gateway_sync_runner() -> GatewaySyncRunner:
    """构建并缓存设备网关同步线程。"""
    return GatewaySyncRunner(get_gateway_sync_service())
```

打开 `backend/app/api/app_factory.py`。把 `from app.runtime import (` 那一段改成（按字母序，只多了第一行）：

```python
from app.runtime import (
    get_gateway_sync_runner,
    get_smartaccess_node_sweeper,
    get_smartaccess_run_sweeper,
    get_workflow_dispatcher,
    get_workflow_repository,
)
```

在 `_stop_smartaccess_node_sweeper` 的后面加两个启停函数：

```python

    @application.on_event("startup")
    def _start_gateway_sync() -> None:
        """启动设备网关同步线程；线程启动后会立刻同步一次。"""
        get_gateway_sync_runner().start()

    @application.on_event("shutdown")
    def _stop_gateway_sync() -> None:
        """停止设备网关同步线程。"""
        get_gateway_sync_runner().stop()
```

打开 `backend/tests/conftest.py`，把自动生效的 `_disable_auth_by_default` 换成：

```python
@pytest.fixture(autouse=True)
def _disable_auth_by_default(monkeypatch):
    """默认关闭鉴权与设备网关发现,避免旧测试受登录依赖和本机网关配置影响。

    需要鉴权的测试可自行 monkeypatch.setattr(get_settings().auth, "enabled", True)；
    需要网关发现的测试自行把 get_settings().gateway.url 设成地址。
    """
    monkeypatch.setattr(get_settings().auth, "enabled", False)
    monkeypatch.setattr(get_settings().gateway, "url", "")
```

- [x] **Step 5: 运行测试，确认通过**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest -q`
Expected: `325 passed`。

- [x] **Step 6: 提交**

```bash
cd E:/github_project/SpecLabOS
git add backend/app backend/tests/conftest.py backend/tests/test_gateway_sync.py
git commit -m "平台从设备网关发现设备" -m "- 新增网关同步服务：拉取托管设备清单，增量注册、更新与注销，网关不可达时保留上一次的清单
- 后台线程启动后立刻同步一次，之后按配置的间隔同步
- 测试默认关闭网关发现，避免本机的网关配置影响测试"
```

### Task 9: 通用的同步执行任务接口

**Files:**
- Modify: `backend/app/schemas/device.py`（加 `DeviceTaskRunRequest`）
- Modify: `backend/app/api/routes/devices.py`（加 `POST /api/devices/{device_key}/tasks/run`）
- Test: `backend/tests/test_device_task_routes.py`

**Interfaces:**
- Consumes: `app.adapters.standard_api_adapter` 的 `TASK_SUCCESS_STATE`（值是 `"COMPLETED"`）、`wait_for_task(client, task_id, *, poll_interval_seconds, timeout_seconds, stop_on_timeout) -> dict`，以及该模块里可替换的 `_clock`、`_sleep`；`app.adapters.standard_api_client.StandardApiError`；`app.adapters.standard_api_config.STANDARD_ADAPTER_TYPE`、`build_standard_client`；Task 7 的 `onboard_standard_device`（测试里用来登记设备）。
- Produces:
  - `DeviceTaskRunRequest`：`task_type: str`（必填）、`params: dict = {}`、`timeout_seconds: float = 60`（大于 0，不超过 600）。
  - `POST /api/devices/{device_key}/tasks/run`：需要该设备的控制权限。成功返回 `{"task_id", "status", "result"}`；设备不存在 404；设备不是标准接口设备 400；任务失败或被停止 502；等待超时 504 并停止设备上的任务。
  - `wait_for_task` 超时时的说明以"等待设备任务完成超时"开头，接口靠它区分超时。

- [x] **Step 1: 写失败的测试**

新建 `backend/tests/test_device_task_routes.py`：

```python
"""同步执行设备任务的接口测试。"""

import mongomock
import pytest
from fastapi.testclient import TestClient

import app.repositories.identity_repository as identity_repo
from app.adapters import standard_api_adapter
from app.adapters.standard_api_config import unregister_standard_device
from app.adapters.standard_capabilities import standard_capability_keys
from app.adapters.standard_onboarding import onboard_standard_device
from app.api.routes import devices
from app.core import auth as auth_module
from app.core.config import get_settings
from app.devices import load_builtin_devices
from app.devices.registry import unregister_capability, unregister_device
from app.repositories.device_permission_repository import DevicePermissionRepository
from app.repositories.identity_repository import UserRepository
from app.services.device_permission_service import DevicePermissionService
from main import app

DEVICE_ID = "ui-demo-01"
TASK_URL = f"/api/devices/{DEVICE_ID}/tasks/run"
FOCUS_PAYLOAD = {"task_type": "camera_focus", "params": {"rt": 8000, "rb": 5000, "s": 3}}
TEST_SECRET = "task-route-test-secret"


class FakeStandardClient:
    """记录调用的假标准客户端，按预设返回任务对象。"""

    def __init__(self, *, final_status: str = "COMPLETED", error=None) -> None:
        """初始化假客户端。

        Args:
            final_status: 查询任务时返回的状态。
            error: 任务失败时的错误信息。
        """
        self.final_status = final_status
        self.error = error
        self.created: list[dict] = []
        self.actions: list[str] = []

    def create_task(self, payload: dict) -> dict:
        """记下下发内容，返回任务 ID。"""
        self.created.append(payload)
        return {"task_id": "T-FAKE00000001", "status": "RUNNING"}

    def get_task(self, task_id: str) -> dict:
        """按预设返回任务状态。"""
        return {"task_id": task_id, "status": self.final_status, "error": self.error}

    def get_task_results(self, task_id: str) -> dict:
        """返回一份结果。"""
        return {
            "task_id": task_id,
            "status": self.final_status,
            "metrics": [],
            "data": {"focused": True},
            "file_ids": [],
        }

    def task_action(self, action: str, task_id: str) -> dict:
        """记下控制动作。"""
        self.actions.append(action)
        return {"task_id": task_id, "status": "CANCELED"}


@pytest.fixture
def fake_client(monkeypatch):
    """把接口用的标准客户端换成假的。"""
    load_builtin_devices()
    client = FakeStandardClient()
    monkeypatch.setattr(devices, "build_standard_client", lambda device_key: client)
    return client


@pytest.fixture
def standard_device():
    """登记一台标准接口设备，用完注销。"""
    onboard_standard_device(device_id=DEVICE_ID, vendor="uidemo", category="界面任务样例")
    yield DEVICE_ID
    unregister_device(DEVICE_ID)
    for key in standard_capability_keys("uidemo"):
        unregister_capability(key)
    unregister_standard_device(DEVICE_ID)


def test_run_task_returns_result(fake_client, standard_device) -> None:
    """同步执行到结束，返回任务编号、状态与结果数据。"""
    response = TestClient(app).post(TASK_URL, json=FOCUS_PAYLOAD)

    assert response.status_code == 200, response.text
    assert response.json() == {
        "task_id": "T-FAKE00000001",
        "status": "COMPLETED",
        "result": {"focused": True},
    }
    created = fake_client.created[0]
    assert created["task_type"] == "camera_focus"
    assert created["params"] == {"rt": 8000, "rb": 5000, "s": 3}
    assert created["auto_start"] is True
    assert created["client_task_id"].startswith("ui-") and len(created["client_task_id"]) == 15
    assert created["remark"].startswith("界面直接执行：")


def test_run_task_requires_control_permission(fake_client, standard_device, monkeypatch) -> None:
    """开启鉴权后，对设备没有控制权限的用户不能执行任务。"""
    monkeypatch.setattr(get_settings().auth, "enabled", True)
    monkeypatch.setattr(get_settings().auth, "secret", TEST_SECRET)
    monkeypatch.setattr(identity_repo, "_USER_CLIENT", mongomock.MongoClient())
    permission_service = DevicePermissionService(
        DevicePermissionRepository(mongomock.MongoClient()["task_route_test"])
    )
    monkeypatch.setattr(devices, "get_device_permission_service", lambda: permission_service)
    UserRepository.get_collection().insert_one(
        {
            "user_id": "u_task",
            "username": "task_user",
            "role": "user",
            "status": "active",
            "organization": "",
            "password_hash": "x",
        }
    )
    token = auth_module.generate_access_token("u_task", "task_user", "user")

    response = TestClient(app).post(TASK_URL, json=FOCUS_PAYLOAD, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 403
    assert fake_client.created == []


def test_run_task_rejects_unknown_and_non_standard_devices(fake_client) -> None:
    """设备不存在返回 404；不是标准接口设备的返回 400，都不会去下发。"""
    client = TestClient(app)

    unknown = client.post("/api/devices/no-such-device/tasks/run", json={"task_type": "x"})
    builtin = client.post("/api/devices/nmr_2278/tasks/run", json={"task_type": "x"})

    assert unknown.status_code == 404
    assert builtin.status_code == 400
    assert "不是标准接口设备" in builtin.json()["detail"]
    assert fake_client.created == []


def test_run_task_reports_device_failure_as_502(fake_client, standard_device) -> None:
    """任务在设备上失败时返回 502，说明里带设备给的错误信息。"""
    fake_client.final_status = "FAILED"
    fake_client.error = {"code": "E-DEVICE-01", "message": "示例故障：缺试剂"}

    response = TestClient(app).post(TASK_URL, json=FOCUS_PAYLOAD)

    assert response.status_code == 502
    assert response.json()["detail"] == "任务FAILED：示例故障：缺试剂"


def test_run_task_times_out_with_504_and_stops_device_task(
    fake_client, standard_device, monkeypatch
) -> None:
    """等不到任务结束返回 504，并按约定停止设备上的任务。"""
    fake_client.final_status = "RUNNING"
    clock = {"now": 1000.0}

    def advance(seconds: float) -> None:
        """不真等，只把假时钟往前拨。"""
        clock["now"] += max(seconds, 1.0) + 1.0

    monkeypatch.setattr(standard_api_adapter, "_clock", lambda: clock["now"])
    monkeypatch.setattr(standard_api_adapter, "_sleep", advance)

    response = TestClient(app).post(
        TASK_URL, json={**FOCUS_PAYLOAD, "timeout_seconds": 30}
    )

    assert response.status_code == 504
    assert "超时" in response.json()["detail"]
    assert fake_client.actions == ["stop"]
```

- [x] **Step 2: 运行测试，确认失败**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest -q tests/test_device_task_routes.py`
Expected: FAIL，5 个用例都返回 404（接口还不存在；`onboard_standard_device` 在 Task 7 已经有了，导入不会报错）。

- [x] **Step 3: 实现接口**

打开 `backend/app/schemas/device.py`，在 `class CameraFocusRequest` 的前面加：

```python
class DeviceTaskRunRequest(BaseModel):
    """同步执行一个设备任务的请求。"""

    task_type: str = Field(min_length=1)
    params: dict = Field(default_factory=dict)
    timeout_seconds: float = Field(default=60, gt=0, le=600)
```

打开 `backend/app/api/routes/devices.py`。在导入块里加下面几行（`from uuid import uuid4` 放在 `from typing import Optional` 的下面；其余三行放在 `from app.api.external_auth import caller_user` 的上面）：

```python
from uuid import uuid4
```

```python
from app.adapters.standard_api_adapter import TASK_SUCCESS_STATE, wait_for_task
from app.adapters.standard_api_client import StandardApiError
from app.adapters.standard_api_config import STANDARD_ADAPTER_TYPE, build_standard_client
```

把 `from app.schemas.device import (` 这一段改成：

```python
from app.schemas.device import (
    CameraFocusRequest,
    DeviceActionField,
    DeviceActionItem,
    DeviceActionListResponse,
    DeviceItem,
    DeviceListResponse,
    DeviceTaskRunRequest,
)
```

在 `list_device_actions` 函数的后面、`get_device_catalog` 的前面加常量和接口：

```python
TASK_RUN_POLL_INTERVAL_SECONDS = 1.0
TASK_RUN_TIMEOUT_MESSAGE_PREFIX = "等待设备任务完成超时"


@router.post("/{device_key}/tasks/run")
def run_device_task(
    device_key: str,
    payload: DeviceTaskRunRequest,
    user: dict = Depends(get_current_user_required),
    permission_service: DevicePermissionService = Depends(_get_permission_service),
) -> dict:
    """同步执行一个任务到结束并返回结果，例如采集表单里的「镜头对焦」。

    设备侧的接口细节都在设备网关或设备自己的标准接口里，平台只认任务类型与参数。

    Args:
        device_key: 设备标识。
        payload: 任务类型、任务参数与最长等待秒数。
        user: 当前登录用户。
        permission_service: 设备权限服务。

    Returns:
        含 task_id、status、result 的字典，result 是任务结果的数据部分。
    """
    permission_service.assert_control(user, [device_key])
    device = get_device_service().get_device(device_key)
    if device is None:
        raise HTTPException(status_code=404, detail="设备不存在")
    if device.adapter_type != STANDARD_ADAPTER_TYPE:
        raise HTTPException(
            status_code=400,
            detail="该设备不是标准接口设备，不能通过任务接口执行",
        )
    try:
        client = build_standard_client(device_key)
    except StandardApiError as exc:
        raise HTTPException(status_code=400, detail=exc.message) from exc
    try:
        task = client.create_task(
            {
                "client_task_id": f"ui-{uuid4().hex[:12]}",
                "task_type": payload.task_type,
                "params": payload.params,
                "auto_start": True,
                "remark": f"界面直接执行：{user.get('username') or 'web'}",
            }
        )
        task_id = str(task.get("task_id") or "")
        if not task_id:
            raise HTTPException(status_code=502, detail="设备没有返回任务 ID")
        final = wait_for_task(
            client,
            task_id,
            poll_interval_seconds=TASK_RUN_POLL_INTERVAL_SECONDS,
            timeout_seconds=payload.timeout_seconds,
            stop_on_timeout=True,
        )
    except StandardApiError as exc:
        timed_out = exc.message.startswith(TASK_RUN_TIMEOUT_MESSAGE_PREFIX)
        raise HTTPException(
            status_code=504 if timed_out else 502, detail=exc.message
        ) from exc
    status = str(final.get("status") or "").upper()
    if status != TASK_SUCCESS_STATE:
        error = final.get("error")
        reason = error.get("message") if isinstance(error, dict) else str(error or "")
        raise HTTPException(status_code=502, detail=f"任务{status}：{reason or status}")
    try:
        results = client.get_task_results(task_id)
    except StandardApiError:
        results = {}
    return {"task_id": task_id, "status": status, "result": results.get("data", results)}
```

- [x] **Step 4: 运行测试，确认通过**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest -q`
Expected: `330 passed`。

- [x] **Step 5: 提交**

```bash
cd E:/github_project/SpecLabOS
git add backend/app backend/tests/test_device_task_routes.py
git commit -m "新增同步执行设备任务的通用接口" -m "- POST /api/devices/{device_key}/tasks/run：下发任务、等到结束、取回结果，需要设备的控制权限
- 任务失败返回 502，等待超时返回 504 并停止设备上的任务
- 平台从此可以不写设备专属接口，镜头对焦这类界面动作都走这里"
```

### Task 10: Raman 切换到网关，清理平台里的专属代码

**Files:**
- Delete: `backend/app/devices/raman_device.py`
- Modify: `backend/app/devices/__init__.py`
- Modify: `backend/app/services/device_status_service.py`
- Modify: `backend/app/services/device_service.py`
- Modify: `backend/app/core/config.py`
- Modify: `backend/app/schemas/device.py`
- Modify: `backend/app/api/routes/devices.py`
- Modify: `frontend/src/services/deviceApi.js`
- Modify: `frontend/src/components/deviceCanvas/RamanCaptureField.jsx`
- Modify: `frontend/src/components/deviceCanvas/CapabilityNodeForm.jsx`
- Modify: `backend/tests/test_device_registry.py`、`backend/tests/test_device_routes.py`、`backend/tests/test_config.py`、`backend/tests/test_gateway_config.py`
- Test: `backend/tests/test_gateway_end_to_end.py`

**Interfaces:**
- Consumes: Task 4 的 `gateway.app.create_app`；Task 8 的 `GatewaySyncService`、`fetch_gateway_devices`；Task 9 的 `POST /api/devices/{device_key}/tasks/run`。
- Produces: 无新的生产代码接口。平台里不再有 Raman 专属代码；`apis.raman` 配置段不再读取。

- [x] **Step 1: 先改会受影响的测试，并写端到端测试**

打开 `backend/tests/test_device_registry.py`，把 `test_builtin_registry_counts_are_complete` 里的三个数字改成：

```python
    assert len(list_devices()) == 11
    assert len(list_capabilities()) == 39
    assert len(list_local_executor_keys()) == 47
```

打开 `backend/tests/test_device_routes.py`，做三处改动。把 `assert len(data["items"]) >= 12` 改成 `>= 11`；把期望集合里的 `"raman_2278",` 这一行删掉；把 `test_list_raman_device_actions_returns_json_parameters` 整个函数换成：

```python
def test_raman_is_no_longer_a_builtin_device():
    """验证 Raman 已迁到设备网关：没配网关时平台里查不到它的动作。"""
    client = TestClient(app)

    response = client.get("/api/devices/raman_2278/actions")

    assert response.status_code == 404
```

打开 `backend/tests/test_config.py`，删掉这一行断言（配置样例里的 `apis.raman` 段保留，用来证明旧配置文件还能正常加载）：

```python
    assert settings.apis.raman.result_base_url == ""
```

打开 `backend/tests/test_gateway_config.py`，把排序测试里的 `order.index("raman_2278")` 换成 `order.index("lcms_2278")`，断言变成：

```python
    assert order.index("ir_2278") < order.index("gw_middle") < order.index("lcms_2278")
```

新建 `backend/tests/test_gateway_end_to_end.py`：

```python
"""端到端：在回环端口上以模拟模式启动设备网关，平台经网关发现设备并执行 Raman 任务。"""

import socket
import sys
import threading
import time
from pathlib import Path

import pytest
import requests
import uvicorn
import yaml
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.services.gateway_sync_service import GatewaySyncService, fetch_gateway_devices
from main import app

GATEWAY_DIR = Path(__file__).resolve().parent.parent.parent / "device-gateway"
DEVICE_ID = "raman_e2e"
STARTUP_TIMEOUT_SECONDS = 10.0


@pytest.fixture(scope="module")
def gateway_url(tmp_path_factory):
    """在回环地址的空闲端口上以模拟模式启动网关，返回它的地址。"""
    tmp_path = tmp_path_factory.mktemp("gateway")
    config_file = tmp_path / "gateway.yaml"
    config_file.write_text(
        yaml.safe_dump(
            {
                "server": {"host": "127.0.0.1", "port": 0},
                "auth": {"token_env": ""},
                "store": {"path": ":memory:", "retention_days": 7},
                "devices": {
                    DEVICE_ID: {
                        "package": "raman",
                        "name": "raman_e2e",
                        "display_order": 4,
                        "sim": True,
                    }
                },
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    sys.path.insert(0, str(GATEWAY_DIR))
    try:
        from gateway.app import create_app
    finally:
        sys.path.remove(str(GATEWAY_DIR))
    gateway_app = create_app(config_file, start_background=False)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(gateway_app, host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, name="gateway-under-test", daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        try:
            if requests.get(f"{base_url}/api/v1/health", timeout=1).status_code == 200:
                break
        except requests.exceptions.RequestException:
            time.sleep(0.05)
    else:
        raise AssertionError("设备网关没有在限定时间内启动")
    yield base_url
    server.should_exit = True
    thread.join(timeout=5)


def test_platform_discovers_and_runs_raman_through_gateway(gateway_url, monkeypatch) -> None:
    """平台经网关发现 Raman、读到它的状态，并通过通用任务接口执行镜头对焦拿回结果。"""
    monkeypatch.setattr(get_settings().gateway, "url", gateway_url)
    live = {"on": True}

    def fetcher(settings):
        """清理阶段返回空清单让平台注销设备，其余时候取网关的真实清单。"""
        return fetch_gateway_devices(settings) if live["on"] else []

    service = GatewaySyncService(fetcher=fetcher)
    try:
        assert service.sync() == {"synced": [DEVICE_ID], "removed": []}

        client = TestClient(app)
        entry = next(
            item for item in client.get("/api/devices").json()["items"] if item["key"] == DEVICE_ID
        )
        assert entry["adapter_type"] == "standard_api"

        refreshed = client.post(f"/api/devices/{DEVICE_ID}/refresh-status")
        assert refreshed.status_code == 200, refreshed.text
        assert refreshed.json()["status_snapshot"]["state"] == "online"

        response = client.post(
            f"/api/devices/{DEVICE_ID}/tasks/run",
            json={"task_type": "camera_focus", "params": {"rt": 8000, "rb": 5000, "s": 3}},
        )

        assert response.status_code == 200, response.text
        body = response.json()
        assert body["status"] == "COMPLETED"
        assert body["task_id"].startswith("T-")
        assert body["result"]["data"]["focused"] is True
    finally:
        live["on"] = False
        assert service.sync() == {"synced": [], "removed": [DEVICE_ID]}
```

- [x] **Step 2: 运行，确认测试因"Raman 还在平台里"而失败**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest -q tests/test_device_registry.py tests/test_device_routes.py`
Expected: FAIL。计数用例报 `assert 12 == 11`，`test_raman_is_no_longer_a_builtin_device` 报 `assert 200 == 404`。

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest -q tests/test_gateway_end_to_end.py`
Expected: `1 passed`。这条是端到端的集成用例，用来证明真实启动的网关、平台同步与通用任务接口能串起来；Task 7 到 Task 9 做完后它就已经具备通过的条件，这次先记下它是通过的，Step 5 在清理 Raman 之后再跑一遍，确认清理没有碰坏这条链路。

- [x] **Step 3: 从平台里清掉 Raman 的专属代码**

```bash
cd E:/github_project/SpecLabOS
git rm -q backend/app/devices/raman_device.py
```

打开 `backend/app/devices/__init__.py`，删掉这一行：

```python
    from app.devices import raman_device  # noqa: F401
```

打开 `backend/app/services/device_status_service.py`，做两处删除。在 `TCP_PROBE_DEVICE_IDS` 里删掉这一行：

```python
    "raman_2278",
```

在 `_build_tcp_probe_urls` 里删掉这一段：

```python
        if device_id == "raman_2278":
            return [
                url for url in (
                    settings.apis.raman.capture_base_url,
                    settings.apis.raman.result_base_url,
                )
                if url
            ]
```

打开 `backend/app/services/device_service.py`，在 `DEVICE_DISPLAY_ORDER` 里删掉这一行：

```python
    "raman_2278": 4,
```

打开 `backend/app/core/config.py`，删掉这一段和它后面的空行：

```python
class RamanApiSettings(BaseModel):
    """Raman 接口配置。"""

    capture_base_url: str = ""
    result_base_url: str = ""
    timeout: int = 60
```

在 `ApiSettings` 里删掉这一行：

```python
    raman: RamanApiSettings = Field(default_factory=RamanApiSettings)
```

打开 `backend/app/schemas/device.py`，删掉文件末尾的这一段：

```python
class CameraFocusRequest(BaseModel):
    """镜头对焦请求参数。"""

    rt: int = 8000
    rb: int = 5000
    s: int = 3
```

打开 `backend/app/api/routes/devices.py`，做三处删除。删掉这一行导入：

```python
from app.devices.raman_device import _get_raman_endpoint, _request_raman
```

在 `from app.schemas.device import (` 那一段里删掉这一行：

```python
    CameraFocusRequest,
```

删掉 `execute_camera_focus` 这个接口函数（从 `@router.post("/{device_key}/camera-focus")` 到它的 `raise HTTPException(status_code=502, detail=f"镜头对焦请求失败: {exc}")`，连同后面的空行）。

- [x] **Step 4: 前端改用通用任务接口，并把专用采集表单套到新的任务节点上**

打开 `frontend/src/services/deviceApi.js`，把 `executeCameraFocus` 函数连同它上面的 JSDoc 整体换成：

```js
/**
 * 同步执行一个设备任务到结束：按标准接口下发、等待完成并取回结果。
 *
 * Args:
 *     deviceKey: 设备唯一标识。
 *     taskType: 任务类型，由设备的能力目录给出。
 *     params: 任务参数。
 *     timeoutSeconds: 最长等待秒数，默认 60。
 *
 * Returns:
 *     { task_id, status, result }，result 是任务结果的数据部分。
 */
export async function runDeviceTask(deviceKey, taskType, params, timeoutSeconds = 60) {
  const response = await http.post(
    `/api/devices/${deviceKey}/tasks/run`,
    { task_type: taskType, params, timeout_seconds: timeoutSeconds },
    { timeout: (timeoutSeconds + 10) * 1000 }
  );
  return response.data;
}
```

打开 `frontend/src/components/deviceCanvas/RamanCaptureField.jsx`，把导入改成：

```js
import { runDeviceTask } from "../../services/deviceApi";
```

把 `handleStartFocus` 换成：

```js
  /** 编排时试对焦：同步执行一个镜头对焦任务，不影响画布内容。 */
  async function handleStartFocus() {
    setFocusing(true);
    setFocusResult(null);
    try {
      const outcome = await runDeviceTask(deviceKey, "camera_focus", FOCUS_DEFAULTS);
      setFocusResult(outcome.result);
    } catch (error) {
      setFocusResult({
        code: -1,
        msg: error?.response?.data?.detail || error.message || "对焦请求失败",
      });
    } finally {
      setFocusing(false);
    }
  }
```

打开 `frontend/src/components/deviceCanvas/CapabilityNodeForm.jsx`。把 `buildOverrides` 连同它上面的 JSDoc 换成：

```js
/**
 * 需要用专用表单的参数：键是参数路径。
 *
 * 历史接口设备按动作匹配，能力键在同类设备间共用，所以不限定设备。
 * 经设备网关接入的设备没有专属动作，按厂商前缀加任务类型匹配：它的采集
 * 节点是标准任务节点，任务参数里的 capture 用同一个专用表单。
 *
 * Args:
 *     data: 节点数据。
 *     taskNode: 是否是标准设备的任务节点。
 *
 * Returns:
 *     参数路径到组件的映射。
 */
function buildOverrides(data, taskNode = false) {
  const isRamanCapture = taskNode
    ? String(data?.actionKey || "").startsWith("raman.") &&
      data?.params?.task_type === "capture"
    : data?.actionKey === "raman.capture";
  if (isRamanCapture) {
    return { capture: RamanCaptureField };
  }
  return {};
}
```

在任务节点的参数表单那一段（`<SchemaFields schema={taskType.params_schema}` 开始的那一段），把 `depth={1}` 的后面加上一行：

```jsx
              overrides={buildOverrides(safe, true)}
```

改完后这一段是：

```jsx
            <SchemaFields
              schema={taskType.params_schema}
              value={safe.params?.params || {}}
              onChange={(path, value) =>
                setParam(path ? `params.${path}` : "params", value)
              }
              disabled={disabled}
              references={references}
              depth={1}
              overrides={buildOverrides(safe, true)}
            />
```

- [x] **Step 5: 运行全部检查**

Run: `cd E:/github_project/SpecLabOS/backend && conda run -n SpecLabOS python -m pytest -q`
Expected: `330 passed`（少了一条 Raman 动作目录的旧用例，多了一条端到端用例）。

Run: `cd E:/github_project/SpecLabOS/frontend && npm run build`
Expected: 最后一行是 `✓ built in …`，没有 `error`。如果报 `'executeCameraFocus' is not defined` 或 `is not exported`，说明还有地方在用旧函数，按报错的文件改掉。

- [x] **Step 6: 提交**

```bash
cd E:/github_project/SpecLabOS
git add backend frontend/src
git commit -m "Raman 切换到设备网关，移除平台里的专属代码" -m "- 删除 Raman 设备模块、探活分支、接口配置与镜头对焦专用接口，注册表计数相应调整
- 采集表单的镜头对焦改调通用任务接口；专用采集表单套到网关接入后的标准任务节点上
- 新增端到端用例：以模拟模式启动网关，平台经网关发现 Raman、读状态并执行镜头对焦"
```

---

## 文档与收尾

### Task 11: 文档

**Files:**
- Create: `device-gateway/README.md`
- Modify: `README.md`（根目录）

**Interfaces:**
- Consumes: 前面十个任务的全部行为。
- Produces: 无代码。`device-gateway/README.md` 是以后写设备包、迁移现有设备的操作手册。

- [x] **Step 1: 写网关的 README**

新建 `device-gateway/README.md`：

````markdown
# SpecLabOS 设备网关

把没按《实验室设备接入 API 标准》（SLS-PR-01）实现的设备包成标准接口，供 SpecLabOS 平台统一调度。一台设备一个设备包，新增设备只动这里，不改平台代码。

## 它做什么

- **位置**：平台与设备之间。平台 → 网关 → 厂商设备接口，平台不再直接调厂商接口。
- **翻译**：各厂商的私有接口在这里被包成统一的"下发任务 → 等终态 → 取结果"。
- **管任务**：给每次调用套上任务编号、状态、幂等键与账本；重启后把遗留的未结束任务标为失败。
- **不做什么**：调度、工作流、模板、权限都在平台。网关除了任务账本，不存业务数据。

## 运行

依赖与后端相同，共用同一个 conda 环境，不需要额外安装。

```powershell
cd device-gateway
copy config\gateway.example.yaml config\gateway.yaml   # 按实际设备填写
conda run -n SpecLabOS python main.py
```

默认监听 8030 端口。配置文件路径可以用环境变量 `DEVICE_GATEWAY_CONFIG` 指定。

启动后验证：

```powershell
curl http://127.0.0.1:8030/api/v1/health
```

返回的业务码是 0 即正常。

## 配置

`config/gateway.yaml`（真实配置不入库，样例见 `config/gateway.example.yaml`）：

| 配置项 | 说明 |
| --- | --- |
| `server.host`、`server.port` | 监听地址与端口 |
| `auth.token_env` | 存放访问令牌的环境变量名；为空时不校验，仅限开发环境 |
| `store.path` | 任务账本的 SQLite 文件路径；目录不存在会自动创建 |
| `store.retention_days` | 已结束任务的保留天数 |
| `devices.<设备标识>.package` | 设备包目录名 |
| `devices.<设备标识>.name`、`location`、`display_order` | 显示名、位置、设备列表里的排序值 |
| `devices.<设备标识>.sim` | `true` 时用设备包的模拟实现，不连硬件 |
| `devices.<设备标识>.enabled` | `false` 时不加载这台设备 |
| `devices.<设备标识>.timeout_seconds` | 设备包调厂商接口的超时时间 |
| `devices.<设备标识>.status_timeout_seconds` | 通知平台：读这台设备状态时用的超时 |
| `devices.<设备标识>.endpoints` | 接口地址等，各个设备包自己约定键名 |

设备的真实地址只放在不入库的配置里；令牌只从环境变量读。配置不合法时网关启动失败，并指出是哪个字段。

## 对外接口

- 每台设备一个标准入口 `/d/{设备标识}/api/v1/…`：设备信息、设备状态、下发任务、任务详情、启动任务、停止任务、任务结果、文件列表与下载、任务列表。
- 网关级：`GET /api/v1/health`（不需要鉴权）、`GET /api/v1/devices`（托管设备清单，平台发现设备用）。
- 没实现的标准动作（暂停、继续、删除任务、方法模板）返回业务码 41001。
- 鉴权：`Authorization: Bearer <令牌>` 或 `X-API-Key: <令牌>`。
- 所有 JSON 接口都用标准 2.3 节的统一包络，业务码见标准 2.4 节。

## 在平台里接入

平台的 `config.yaml` 加一节，然后重启后端：

```yaml
gateway:
  url: http://127.0.0.1:8030
  token_env: DEVICE_GATEWAY_TOKEN
  sync_interval_seconds: 60
```

后端启动时会从网关同步一次设备清单，之后按间隔同步。网关里的设备标识就是平台里的设备标识，设备权限、模板里的设备引用都按它对应。`url` 留空时平台的行为与没有网关时完全一样。

## 写一个设备包

一台设备一个目录 `devices/<包名>/`，包名用英文小写。设备包只依赖 `gateway.device_base`、`gateway.envelope`、`gateway.errors`，包内其它模块用相对导入。

```text
devices/<包名>/
  __init__.py
  device.yaml     类型声明
  device.py       设备类：一种任务类型一个方法
  simulator.py    模拟实现，不连硬件
  tests/          包内测试
```

1. 复制 `devices/_template/`，改目录名。
2. 在 `device.yaml` 里声明类型。`vendor` 是平台能力键的前缀（如 `demo.task_create`）：

   ```yaml
   device_type: DemoSpectrometer
   vendor: demo
   model: Demo-1000
   category: 示例设备
   description: 一句话说明
   ```

3. 在 `device.py` 里写设备类。**一个动作一个任务类型**：瞬时任务调一次设备就返回，返回值是任务结果；耗时任务在自己的方法里循环轮询。

   ```python
   class DemoDevice(Device):
       """示例设备。"""

       def __init__(self, instance, profile):
           super().__init__(instance, profile)
           self._client = DemoSimulator() if instance.sim else DemoClient(instance)

       def get_status(self) -> dict:
           """设备接口不可达时抛 DeviceUnreachable，平台会把设备标为离线。"""
           self._client.probe()
           return {"status": "IDLE"}

       @task_type("measure", name="测量", params_schema=MEASURE_SCHEMA)
       def measure(self, params: dict, task: TaskContext) -> dict:
           """瞬时任务。"""
           return self._client.measure(params["sample"])

       @task_type("long_run", name="长时间运行", params_schema=LONG_RUN_SCHEMA)
       def long_run(self, params: dict, task: TaskContext) -> dict:
           """耗时任务：每一步上报进度，用 task.sleep 等待，收到停止请求时它会抛 TaskCanceled。"""
           task.on_stop(self._client.stop)          # 可选：停止时要调的厂商接口
           for step in range(1, 11):
               task.report(step * 10, f"第 {step} 步")
               task.sleep(1)
           return {"done": True}
   ```

   任务方法里抛 `DeviceError` 表示设备侧业务错误，任务会记为失败并带上原因。

4. 写模拟实现和测试。测试不连硬件，需要验证厂商调用时用假的 HTTP 服务（参考 `devices/raman/tests/`）。

设备包的写法是否合规由标准一致性测试把关。在 `tests/test_conformance.py` 的 `TARGETS` 里为你的设备包登记一行（包目录、实例配置、一个用来验证下发的任务类型和参数）：

```python
pytest.param(ROOT_DIR / "devices" / "<包名>", {}, "<任务类型>", {<参数>}, id="<包名>"),
```

跑测试：

```powershell
cd device-gateway
conda run -n SpecLabOS python -m pytest -q
```

## 把平台里现有的设备迁进来

固定六步，每台设备一次独立的小改动：

1. 复制设备包模板，把平台里这个设备模块的厂商调用搬进设备包，一个动作一个任务类型。`vendor` 沿用原能力键的前缀（如 `raman`），设备标识沿用原来的（如 `raman_2278`）。
2. 写模拟实现和包内测试，在 `TARGETS` 里登记，过标准一致性测试。
3. 在 `config/gateway.yaml` 里加上这台设备，先设 `sim: true` 自测，再改成真实地址。
4. 重启网关，确认平台的设备列表里这台设备来自网关（接入方式是标准接口）。
5. 删除平台里对应的设备模块、按设备标识写的探活分支、接口配置，调整 `tests/test_device_registry.py` 里的计数。界面上的专属按钮改调 `POST /api/devices/{device_key}/tasks/run`。
6. 真机验收：设备状态、画布编排下发、运行详情。

同型号的多台设备共用一个设备包，只是实例配置不同。

## 行为约定

- **一台设备同一时刻只执行一个任务**。设备忙时，创建任务和启动任务都返回 41002。
- **停止**：对还没启动的任务立即记为 CANCELED；对执行中的任务发出停止请求后立即返回，任务方法退出后才落为 CANCELED。停止接口不会等设备真正停下。
- **幂等**：同一台设备里 `client_task_id` 重复提交返回已有任务。
- **重启**：启动时把上次没结束的任务标为 FAILED，原因是"网关重启，任务被中断"。
- **清理**：启动时和每天一次，删除超过保留天数的已结束任务。
- **坏包隔离**：一个设备包加载失败只影响它自己，其余设备照常；错误记在日志里。

## 目录结构

```text
device-gateway/
  main.py             入口
  gateway/            通用宿主：配置、包络、设备包契约、账本、任务管理、路由、装配
  devices/            设备包，一台设备一个目录；_template 是模板
  config/             配置样例与不入库的真实配置
  tests/              框架测试与标准一致性测试
```
````

- [x] **Step 2: 更新根目录 README**

打开根目录 `README.md`，做三处改动。

在 `## 当前接口状态` 的"任务"列表末尾加一行：

```markdown
  - `POST /api/devices/{device_key}/tasks/run`（同步执行一个任务到结束，界面上的按钮用）
```

在 `### 标准接口设备接入` 一节的第一段后面加一段：

```markdown
设备自己没有实现这套标准时，走设备网关：网关把每台设备包成标准接口，平台只认标准接口，见下面的「设备网关」一节。
```

在 `## SmartDataHub 数据入库` 之前插入一节：

```markdown
## 设备网关

没按《实验室设备接入 API 标准》实现的设备，通过设备网关接入：网关把每台设备包成标准接口，平台只认标准接口。一台设备一个设备包，新增设备只动网关，不改平台代码。

- 启动：按 `device-gateway/config/gateway.example.yaml` 准备好配置后，`cd device-gateway && conda run -n SpecLabOS python main.py`，默认监听 8030 端口。
- 平台配置：`config.yaml` 里加 `gateway.url`、`gateway.token_env`、`gateway.sync_interval_seconds`；后端启动后自动从网关发现设备。
- 接口：每台设备一个标准入口 `/d/{device_id}/api/v1/…`；网关级 `GET /api/v1/devices` 与 `GET /api/v1/health`。

编写设备包、把现有设备迁进网关的说明见 [device-gateway/README.md](device-gateway/README.md)。
```

- [x] **Step 3: 检查文档与实际一致**

Run: `cd E:/github_project/SpecLabOS && grep -n "camera-focus\|executeCameraFocus" -r backend/app frontend/src README.md device-gateway/README.md`
Expected: 没有输出（旧接口和旧函数在代码与文档里都不再出现）。

Run: `cd E:/github_project/SpecLabOS && grep -c "tasks/run" README.md`
Expected: `2`（接口状态一节与设备网关一节各一处）。

- [x] **Step 4: 提交**

```bash
cd E:/github_project/SpecLabOS
git add README.md device-gateway/README.md
git commit -m "文档：设备网关的使用说明、设备包编写指南与迁移手册" -m "- 根 README 增加设备网关一节与同步执行任务接口
- 网关 README 覆盖运行、配置、对外接口、平台接入、编写设备包、迁移现有设备与行为约定"
```

---

## 收尾

- 版本号不在功能分支上改。设备网关与画布编排在同一条分支上，一起合入 `develop` 时把 `frontend/package.json` 的版本升一个次版本号（1.7.0 到 1.8.0），并同步 `frontend/src/layout/AppSidebar.jsx` 里显示的版本文字。
- 升级说明：Raman 的接口地址从后端 `config.yaml` 的 `apis.raman` 挪到网关的 `config/gateway.yaml`。后端配置里旧的 `apis.raman` 段可以留着，不再读取。
- 提交前确认 `git status` 里没有把 `docs/` 下的 Word 临时文件、根目录的 `test.py` 与 `uv.lock`、网关的 `config/gateway.yaml` 与 `data/` 带进提交。
- 完整流程与真机验收由项目负责人按设计文档第 14 节进行；开发侧不做浏览器走查。


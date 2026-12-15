# SpecLabOS 内置设备网关

将未按《实验室设备接入 API 标准》（SLS-PR-01）实现的非标 API 设备统一封装成标准设备契约，直接内置在 SpecLabOS 后端进程中运行。一台设备一个设备包，新增设备只动这里与配置文件，不改平台核心代码。

## 它做什么

- **进程内直连**：平台通过 `InProcessGatewayClient` 直接调用设备包与 `TaskManager`，免去独立端口（8030）、令牌配置与发现同步延迟。
- **统一翻译**：各厂商私有 HTTP 接口在这里包成统一的"下发任务 → 等终态 → 取结果"。
- **任务管理**：为每次调用维护任务编号、状态机、幂等键、每台设备串行执行与 SQLite 任务账本；重启后自动把遗留未结束任务标为失败，优雅关闭时先向在跑任务发停止请求。
- **扩展兼容**：平台原有的 `standard_api` HTTP 适配器仍然保留，外部原生支持 SLS-PR-01 的设备或独立部署的边缘服务仍可直接接入。

## 配置

配置文件位于项目根目录下的 `config/gateway.yaml`（真实配置不入库，样例见 `config/gateway.example.yaml`），也可用环境变量 `DEVICE_GATEWAY_CONFIG` 指定路径：

| 配置项 | 说明 |
| --- | --- |
| `store.path` | 任务账本 SQLite 文件路径（相对项目根目录解析，默认 `data/gateway.sqlite3`） |
| `store.retention_days` | 已结束任务的保留天数（默认 7 天） |
| `devices.<设备标识>.package` | 设备包目录名（位于 `backend/app/device_gateway/devices/`） |
| `devices.<设备标识>.name`、`location`、`display_order` | 显示名、位置、设备列表排序值 |
| `devices.<设备标识>.sim` | `true` 时使用设备包的模拟实现，不连硬件 |
| `devices.<设备标识>.enabled` | `false` 时不加载这台设备 |
| `devices.<设备标识>.timeout_seconds` | 设备包调厂商接口的超时时间（秒） |
| `devices.<设备标识>.status_timeout_seconds` | 读这台设备状态时用的超时时间（秒） |
| `devices.<设备标识>.endpoints` | 厂商接口地址等，由各设备包自己约定键名 |

首次运行前从样例复制一份配置，然后直接启动后端即可：

```powershell
copy config\gateway.example.yaml config\gateway.yaml
cd backend
conda run -n SpecLabOS uvicorn main:app --port 8010
```

## 写一个新设备包

一台设备一个目录 `backend/app/device_gateway/devices/<包名>/`，包名用英文小写。设备包只依赖 `app.device_gateway.device_base`、`app.device_gateway.envelope`、`app.device_gateway.errors`，包内其它模块用相对导入。

```text
backend/app/device_gateway/devices/<包名>/
  __init__.py
  device.yaml     类型声明（device_type 对应 images/ 下的设备图名）
  device.py       设备类：继承 Device，一种任务类型一个 @task_type 方法
  vendor.py       厂商 HTTP 客户端（纯模拟设备可暂不写）
  simulator.py    模拟实现，不连硬件
```

1. 复制 `backend/app/device_gateway/devices/_template/` 并改目录名。
2. 编辑 `device.yaml`：`vendor` 是平台能力键前缀（如 `demo.task_create`），`device_type` 用于自动匹配 `images/` 下的设备图片。
3. 在 `device.py` 里实现 `get_status()` 与各 `@task_type(...)` 方法：
   - 瞬时任务调一次设备就返回结果字典；耗时任务在方法里循环轮询，用 `task.report()` 上报进度、用 `task.sleep()` 等待（收到停止请求会抛 `TaskCanceled`）、用 `task.on_stop()` 登记厂商停止接口。
   - 厂商接口连不上/超时抛 `DeviceUnreachable`（平台标离线），设备侧业务错误抛 `DeviceError`。
   - 长文本字符串参数可在 `params_schema` 中加 `"format": "textarea"`，前端画布会自动渲染整行多行文本框。
4. 在 `backend/tests/device_gateway/test_conformance.py` 的 `TARGETS` 里登记一行，运行测试：

```powershell
cd backend
conda run -n SpecLabOS python -m pytest -q
```

5. 在 `config/gateway.yaml` 中加入实例配置，重启后端即可在设备列表与工作流画布中使用。

## 目录结构

```text
backend/app/device_gateway/
  config.py         读取与校验 config/gateway.yaml
  device_base.py    设备包基类 Device、@task_type、TaskContext
  envelope.py       标准包络与业务码
  errors.py         DeviceError、DeviceUnreachable、TaskCanceled
  loader.py         扫描并实例化设备包（坏包隔离）
  store.py          SQLite 任务账本
  tasks.py          TaskManager（状态机、幂等、每设备串行、重启恢复、优雅关闭）
  local_client.py   InProcessGatewayClient（进程内标准客户端）
  routes.py         标准接口路由器（用于一致性测试与按需挂载）
  runtime.py        EmbeddedDeviceGateway 生命周期与到期清理线程
  devices/          设备包（_template + demo、raman、nmr、pi、gpc、ir、lcms、resin、metal_108、cat_108、micro_108）
```

## 演示设备包 demo

`devices/demo/` 是一台纯模拟的标准设备（设备类型 `DemoAnalyzer`），不连硬件、不需要 `endpoints`，用来调试与演示 SLS-PR-01 的完整任务生命周期。四种任务类型：

| 任务类型 | 说明 |
| --- | --- |
| `measure` 测量 | 瞬时任务，下发后立即完成并返回结果 |
| `long_run` 长时间运行 | 耗时任务，按秒数分 10 步上报进度，等待期间可停止 |
| `fail` 必然失败 | 演示设备侧业务错误如何上报 |
| `export_report` 导出报告 | 生成 CSV 与文本结果文件各一份，可下载 |

在 `config/gateway.yaml` 里加一个实例即可使用（样例已含 `demo_01`）：

```yaml
devices:
  demo_01:
    package: demo
    name: demo_01
    display_order: -1
    sim: true
```

工作流模板页的「载入演示模板」会基于这台设备生成一条走完「下发（仅创建）→ 查询状态 → 启动 → 等待 → 查询状态 → 取结果 → 导出报告 → 取文件」的模板，其中启动、查询、取结果节点用参数引用 `${步骤ID.task_id}` 拿到上一步创建的任务 ID。

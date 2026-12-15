# 设备网关（API 设备接入服务）：设计

> 日期：2026-12-11
> 分支：`feature/device-canvas-workflow`（与画布编排同一条分支，一起合入 `develop`；项目负责人 2026-12-11 决定）
> 关联文档：`2026-12-11-api-device-canvas-workflow-design.md`、SLS-PR-01（SmartLabStandards 仓库的 `protocols/device-access-api-standard.md`）

## 1. 目标

现有的 API 接入设备各自调用厂商私有接口，接入代码散落在平台核心里，新接一台设备要改好几处。这次把这些收拢成一个独立的**设备网关**：每台设备一个设备包，网关把设备包对外包成 SLS-PR-01 标准接口，平台调度只认标准接口。

本次要做到四件事：

1. **平台不再堆设备代码**：设备怎么调、有哪些能力，全部在网关的设备包里；新增一台 API 设备只动网关。
2. **所有 API 设备一种接法**：平台用现有的标准适配器对接网关，原生支持标准的设备仍然可以直连，调度器看到的是同一种设备。
3. **设备配置只有一份**：设备注册与连接配置以网关为准，平台从网关发现设备。
4. **验证一条完整的迁移路径**：Raman 作为试点迁进网关，平台里对应的专属代码清掉；其余 11 台按迁移手册逐台进行。

为多工站调度打基础：网关让每台 API 设备都有统一的"下发任务 → 等终态 → 取结果"语义。

## 2. 已确定的决策

| 议题 | 决定 |
| --- | --- |
| 总体方案 | 独立的设备网关服务，对外只实现 SLS-PR-01 标准接口，另加一个托管设备清单接口；平台复用现有的标准适配器，不为网关写新协议 |
| 动作映射 | 现有设备的一个动作对应一种任务类型。瞬时任务调一次厂商接口就完成；耗时任务由设备包自己轮询到结束 |
| 迁移节奏 | 先做网关框架与 Raman 试点，平台按设备切换；其余 11 台逐台迁移，每台是一次独立的小改动 |
| 配置归属 | 设备注册与连接配置以网关为准；平台启动时与定时从网关发现设备 |
| 设备标识 | 沿用现有标识（如 `raman_2278`），权限、模板里的设备引用不受影响 |
| 任务并发 | 每台设备同一时刻只执行一个任务，与平台按设备加锁的调度口径一致 |
| SmartAccess | 不动。接入方式不同（设备端主动连接），代码本来就独立 |
| 参考项目 | 只借 Uni-Lab-OS 的设计：设备类型与实例分离、装饰器声明能力、统一任务信封、不连硬件的模拟层。不抄代码（GPL-3.0），不引入 ROS |
| 技术栈 | Python 3.12、FastAPI、Pydantic 2、requests；依赖是后端的子集，共用同一个 conda 环境，不新增第三方包；任务账本用标准库 SQLite |
| 测试 | 沿用 pytest，不连真实设备；完整流程与真机验收由项目负责人做；前端只做构建检查 |

## 3. 名词

- **设备网关**：本次新增的独立服务，托管设备包，对外提供标准接口。
- **设备包**：`device-gateway/devices/` 下的一个目录，一台设备（或一个设备型号）一个包，包含驱动、类型声明、模拟实现和测试。
- **设备类型**：设备包声明的东西——型号、厂商、分类、支持哪些任务类型。
- **设备实例**：配置里的一台真实设备——标识、名称、接口地址。同一个设备包可以对应多台实例（如树脂工作站的三台）。
- **任务类型**：标准里的 `task_type`，对应现有设备的一个动作。
- **瞬时任务、耗时任务**：瞬时任务调一次厂商接口就结束；耗时任务在设备包里循环轮询厂商接口直到结束。
- **设备发现**：平台调用网关的设备清单接口，把托管的设备注册进平台。

## 4. 总体结构与数据流

```mermaid
flowchart LR
  subgraph 平台
    SYNC[设备发现同步] --> REG[(设备注册表)]
    DISP[调度器与工作流引擎] --> ADP[标准适配器]
    POLL[设备状态巡检] --> ADP
    RUN[通用任务接口] --> ADP
  end
  subgraph 网关
    LIST[设备清单接口]
    FAC[每台设备一个标准入口]
    TM[任务管理器与 SQLite 账本]
    PKG[设备包 raman 等]
  end
  SYNC -->|GET /api/v1/devices| LIST
  ADP -->|/devices/设备标识/api/v1/…| FAC --> TM --> PKG --> DEV[厂商设备接口]
```

```text
① 发现  平台启动时与定时调网关的设备清单接口，把每台设备注册成标准接口设备
② 编排  平台读设备的标准设备信息接口生成画布节点库（现有逻辑，不改）
③ 下发  调度器 → 标准适配器 → 网关的任务接口 → 设备包调厂商接口
④ 状态  平台巡检 → 网关的设备状态接口 → 设备包探测设备
⑤ 对焦  采集表单的「镜头对焦」→ 平台通用任务接口 → 网关任务 camera_focus，等到结束返回
```

## 5. 网关

### 5.1 目录与运行

仓库根目录新增 `device-gateway/`，与 `backend/`、`frontend/` 平级。独立的 FastAPI 服务，可与后端同机部署，也可单独部署到仪器旁边的电脑。

```text
device-gateway/
  main.py                  uvicorn 入口
  README.md                运行方式、配置说明、设备包编写指南、迁移手册
  requirements.txt         fastapi、uvicorn、pydantic、PyYAML、requests、jsonschema、pytest，都是后端已有的依赖，版本一致
  gateway/
    app.py                 应用装配、鉴权、按设备挂载路由
    envelope.py            统一包络与业务错误码
    errors.py              DeviceError、TaskCanceled
    device_base.py         设备包基类、@task_type 装饰器、TaskContext
    tasks.py               任务管理器
    store.py               SQLite 任务账本
    loader.py              扫描并实例化设备包
    routes.py              标准接口路由与网关级接口
  devices/
    _template/             设备包模板，不被加载
    raman/                 一台设备一个包
      device.yaml          类型声明
      device.py            RamanDevice
      simulator.py         模拟实现
      tests/
  config/
    gateway.example.yaml   配置样例，入库
    gateway.yaml           真实配置，不入库
  tests/                   框架测试与标准一致性测试
```

启动：`cd device-gateway && conda run -n SpecLabOS uvicorn main:app --port 8030`。默认端口 8030。

### 5.2 配置

网关级配置 `config/gateway.yaml`（也可用环境变量 `DEVICE_GATEWAY_CONFIG` 指定路径）：

```yaml
server:
  host: 0.0.0.0
  port: 8030
auth:
  token_env: DEVICE_GATEWAY_TOKEN     # 存放令牌的环境变量名；为空时不校验，仅限开发
store:
  path: data/gateway.sqlite3          # 任务账本
  retention_days: 7                   # 终态任务保留天数
devices:
  raman_2278:                         # 键就是设备标识，沿用现有的
    package: raman                    # 对应 devices/ 下的目录名
    name: raman_2278
    location: A-118
    display_order: 4
    sim: false                        # true 时用设备包的模拟实现，不连硬件
    timeout_seconds: 60               # 调厂商接口的超时
    status_timeout_seconds: 2         # 通知平台：读这台设备状态时用的超时
    endpoints:
      capture_base_url: http://<设备地址>:<端口>
      result_base_url: http://<设备地址>:<端口>
```

- 真实地址只放在不入库的 `gateway.yaml` 里；令牌只从环境变量读。
- 配置用 Pydantic 严格校验，启动时校验失败直接报错退出，并指出是哪个字段。
- `enabled: false` 的实例不加载，也不会出现在设备清单里。

设备类型声明 `devices/raman/device.yaml`：

```yaml
device_type: RamanSpectrometer
vendor: raman          # 平台能力键的前缀，如 raman.task_create
model: Raman
category: 拉曼光谱仪
description: 拉曼光谱仪
```

### 5.3 设备包契约

设备包有明确的基类，不靠隐式约定。`devices/<包名>/device.py` 里定义一个继承 `gateway.device_base.Device` 的类，网关用实例配置构造它。

```python
class RamanDevice(Device):
    """拉曼光谱仪：一个动作一个任务类型。"""

    @task_type("capture", name="采集", params_schema=CAPTURE_SCHEMA)
    def capture(self, params: dict, task: TaskContext) -> dict:
        return self._client.capture(params["req_id"], params["capture"])
```

| 成员 | 说明 |
| --- | --- |
| `__init__(self, instance)` | `instance` 是这台设备的实例配置。设备包根据 `instance.sim` 决定用真实厂商客户端还是模拟实现 |
| `get_status(self) -> dict` | 返回设备状态对象：`status` 取 `IDLE`、`BUSY`、`MAINTENANCE`、`ERROR`，可带 `error`、`components`。接口不可达时抛异常，由网关转成标准错误码 |
| `@task_type(...)` 装饰的方法 | 一种任务类型一个方法。入参 `params` 是校验过的任务参数，`task` 是任务上下文；返回值是任务结果的 `data`，返回 `None` 表示没有结果 |
| `task.report(progress, step)` | 耗时任务上报进度与当前步骤 |
| `task.sleep(seconds)` | 耗时任务轮询间的等待，收到停止请求时抛 `TaskCanceled` |
| `task.cancel_requested`、`task.on_stop(fn)` | 感知停止请求；`on_stop` 登记的函数在收到停止请求时由网关调用，用来调厂商的停止接口 |
| `list_files(task)`、`read_file(task, file_id)` | 可选。有结果文件的设备包实现它们；不实现时文件列表为空 |

约定：

- 任务方法运行在这台设备专属的工作线程里，可以阻塞。
- 任务方法抛 `DeviceError` 表示设备侧业务错误；抛其它异常按设备内部错误处理；抛 `TaskCanceled` 时任务记为被停止。
- 任务类型在加载时登记：参数定义由装饰器给出，网关据此生成设备信息里的 `task_types` 和标准能力键。
- **加载隔离**：启动时扫描 `devices/`（下划线开头的目录不加载）。一个包导入失败或构造失败只影响它自己，记错误日志，其余设备照常。
- **模拟模式**：`sim: true` 时设备包使用自己的模拟实现。模拟实现和真实实现走同一个契约，是测试和演示用的。

### 5.4 任务管理

- 任务对象的字段与标准 4.5 一致：任务 ID、幂等键、任务类型、状态、进度、当前步骤、实际参数、错误、创建/开始/结束时间、结果是否就绪。
- 任务 ID 形如 `T-` 加 12 位十六进制。幂等键在同一台设备内唯一，重复提交返回已存在的任务。
- 状态只用 `CREATED`、`RUNNING`、`COMPLETED`、`FAILED`、`CANCELED`。不做设备内排队，`support_queue` 为 `false`。
- `auto_start=true` 的任务创建后立即执行；`auto_start=false` 的任务停在 `CREATED`，等启动接口。
- **每台设备同一时刻只执行一个任务**。设备有任务在执行时，创建任务和启动任务都返回 `41002`。
- **停止**：对未结束的任务发出停止请求后立即返回当时的任务对象，不等设备真正停下。任务方法退出后任务记为 `CANCELED`；如果它在停止生效前已经正常结束，就保持原来的终态。对已结束的任务再停止返回 `40901`。
- **账本**：任务记录写 SQLite，文件路径可配，测试用内存库。
- **重启**：启动时把上次的未结束任务标为 `FAILED`，错误为 `{"code": "E-GATEWAY-01", "message": "网关重启，任务被中断"}`。
- **清理**：启动时和每天一次，删除超过保留天数的已结束任务。
- 暂停与继续这次不做，网关不会声明这两个能力。

### 5.5 接口

每台设备一个标准入口，前缀 `/devices/{device_id}/api/v1`：

| 接口 | 级别 | 说明 |
| --- | --- | --- |
| `GET /device/info` | L0 | 设备信息。类型信息取自 `device.yaml`，任务类型取自设备包的登记；`api_version` 为 `1.0`，`support_callback` 与 `support_queue` 为 `false` |
| `GET /device/status` | L0 | 调设备包的 `get_status`；有任务在执行时状态为 `BUSY` 并带上当前任务 ID |
| `POST /tasks` | L0 | 校验任务类型与参数（按参数定义做完整校验）后创建任务 |
| `GET /tasks/{task_id}` | L0 | 任务详情 |
| `POST /tasks/{task_id}/stop` | L0 | 停止任务 |
| `GET /tasks/{task_id}/results` | L0 | 任务结果；未结束或结果未就绪返回 `40901` |
| `GET /tasks/{task_id}/files`、文件下载 | L0 | 结果文件；设备包没实现时文件列表为空 |
| `POST /tasks/{task_id}/start` | L1 | 启动 `CREATED` 的任务 |
| `GET /tasks` | L1 | 按状态、任务类型过滤的任务列表，分页 |

- 能力声明固定为 `task.create`、`task.stop`、`task.start`、`task.list`。暂停、继续、方法模板、任务删除、事件回调这次不实现。
- 平台给设备配的地址就是 `http://网关/devices/{device_id}`，现有的标准客户端会自己补上 `/api/v1`，不用改。

网关级接口：

| 接口 | 用途 |
| --- | --- |
| `GET /api/v1/health` | 存活检查，不需要鉴权，只返回状态与网关版本 |
| `GET /api/v1/devices` | 托管设备清单，平台发现用 |

设备清单每项：

```json
{
  "device_id": "raman_2278",
  "device_type": "RamanSpectrometer",
  "vendor": "raman",
  "model": "Raman",
  "name": "raman_2278",
  "location": "A-118",
  "category": "拉曼光谱仪",
  "description": "拉曼光谱仪",
  "sim": false,
  "display_order": 4,
  "status_timeout_seconds": 2,
  "base_path": "/devices/raman_2278",
  "info": { "capabilities": ["task.create"], "task_types": [] }
}
```

示例里的 `capabilities` 和 `task_types` 只示意了形状。`info` 与该设备的 `GET /device/info` 内容一致。清单只返回静态信息，不探测设备，保证平台同步时不被离线设备拖住。

鉴权：接受 `Authorization: Bearer {token}` 或 `X-API-Key: {key}`，令牌取自配置指定的环境变量。鉴权失败返回 `40101`。

## 6. Raman 设备包（试点）

设备标识 `raman_2278`，能力键前缀 `raman`。现有三个动作原样变成三种任务类型：

| 任务类型 | 名称 | 参数 | 厂商接口 |
| --- | --- | --- | --- |
| `capture` | 采集 | `req_id`（必填）、`capture`（必填，对象） | `POST {capture_base_url}/raman/jy/capture`，请求体 `{req_id, capture}` |
| `camera_focus` | 镜头对焦 | `rt`、`rb`、`s`（必填，数字） | `POST {capture_base_url}/raman/jy/camera`，请求体 `{rt, rb, s, method: 0}` |
| `get_result` | 查询任务结果 | `req_id`（必填） | `GET {result_base_url}/raman/jy/result?req_id=…` |

- 三个都是瞬时任务：调一次厂商接口，把厂商的 JSON 响应原样作为任务结果返回；响应不是 JSON 时返回 `{"raw_text": 响应文本}`，与现在一致。
- 厂商接口返回 HTTP 错误时抛 `DeviceError`，连不上或超时按设备接口不可达处理。
- **设备状态**：与现在的探活一致——对 `capture_base_url` 和 `result_base_url` 做端口可达性探测，两个并行，总时长不超过 1 秒。任一可达为 `IDLE`，都不可达时抛异常，网关返回 `50001`，平台据此把设备标为离线。
- **模拟实现**：`sim: true` 时三个任务类型返回固定的成功响应，状态为 `IDLE`。
- 仓库里没有厂商结果接口的返回样例，无法判断一次采集何时完成，所以这次不做"采集并等待结果"的耗时任务。以后拿到返回结构再按第 5.3 节的耗时任务写法补上。

## 7. 平台侧改动

### 7.1 配置

平台 `config.yaml` 新增一节：

```yaml
gateway:
  url: http://127.0.0.1:8030
  token_env: DEVICE_GATEWAY_TOKEN
  sync_interval_seconds: 60
```

`url` 为空时设备发现关闭，平台行为与现在完全一致。

### 7.2 设备发现同步

新增网关同步服务和一个后台线程，线程的写法参照现有的 SmartAccess 超时扫描器。

- **时机**：后端启动时在内置设备加载之后同步一次，之后每隔 `sync_interval_seconds` 同步一次。
- **注册**：对清单里的每台设备，注册成 `standard_api` 类型的设备，能力为该厂商的一组标准能力，接口地址指向 `http://网关/devices/{device_id}`，令牌取 `token_env` 指向的环境变量，状态查询超时取清单里的 `status_timeout_seconds`。名称、位置、分类、设备类型取清单里的值，排序值取 `display_order`，模拟标记取 `sim`。
- **增删改**：按设备标识比对。新出现的注册，信息变了的更新，清单里不再有的注销。只注销由网关注册过的设备，不动内置设备。
- **网关不可达**：保留上一次的清单并记日志，设备状态巡检会把这些设备标为离线。
- **与内置设备撞标识**：网关注册的设备覆盖同标识的内置设备，并记一条警告。迁移期间才会有这种情况。
- **不持久化**：清单只放在内存里。后端重启时网关恰好不可达的话，这些设备要等网关恢复后的下一次同步才出现。

"登记一台标准设备实例"这段逻辑现在写在按配置文件加载的代码里，抽成一个共用函数，配置加载和网关同步都调它。

设备资源模型加一个可选的排序值；设备列表排序时优先用它，没有的才查现在那张按设备标识写死的顺序表。

### 7.3 通用任务接口

新增 `POST /api/devices/{device_key}/tasks/run`，同步执行一个任务到结束：

- 请求体：`task_type`（必填）、`params`（对象，默认空）、`timeout_seconds`（默认 60）。
- 权限：需要该设备的控制权限。
- 行为：按标准接口下发任务并等它结束，然后取结果返回 `{"task_id", "status", "result"}`。轮询间隔 1 秒。
- 失败：设备不存在返回 404；设备不是标准接口设备返回 400；任务失败或被停止返回 502，说明里带设备给的错误信息；等待超时返回 504，并按标准停止设备上的任务。

### 7.4 Raman 专属代码清理

- 删除 Raman 设备模块，内置设备不再导入它。
- 删除设备状态服务里按设备标识写的 Raman 探活分支与地址列表，顺序表里删掉 Raman 一项。
- 删除镜头对焦专用接口和它的请求模型；路由里不再引用 Raman 设备模块的函数。
- 平台配置模型里删掉 Raman 接口配置一节。旧配置文件里留着 `apis.raman` 也不会报错，只是不再读取。
- 注册表计数测试的数字相应减一：设备 11 台、能力 39 项、执行器 47 项。

### 7.5 前端

- Raman 采集表单的「镜头对焦」按钮改为调通用任务接口，传任务类型 `camera_focus`。接口层把原来的镜头对焦函数换成通用的"同步执行任务"函数。
- Raman 迁走后在画布里是标准任务节点（动作键 `raman.task_create`，任务类型 `capture`），不再是旧的动作节点。专用采集表单改为同时按"厂商前缀加任务类型"匹配，套到这个任务节点的 `capture` 参数上，默认采集参数、JSON 切换与对焦按钮都保留。
- 其余页面由现有数据驱动，不改。

## 8. 错误处理

网关按标准返回业务码，平台现有逻辑自动消化：

| 场景 | 网关返回 | 平台表现 |
| --- | --- | --- |
| 厂商接口连不上或超时 | `50001`，说明"设备接口不可达：…" | 状态巡检：设备标离线；任务步骤：失败并写明原因 |
| 厂商接口返回 HTTP 错误，或设备包抛 `DeviceError` | `42001` | 步骤失败 |
| 参数不符合任务类型的定义、任务类型不存在 | `40001` | 步骤失败 |
| 设备有任务在执行 | `41002` | 步骤失败 |
| 对已结束的任务启动或停止 | `40901` | 步骤失败 |
| 任务或文件不存在 | `40401` | 步骤失败 |
| 设备包抛了未预期的异常 | 网关兜住，任务记为失败，`50001`，记日志 | 不影响网关和其它设备 |
| 网关重启 | 未结束的任务标为失败并注明原因 | 平台的启动清理逻辑不变 |
| 网关鉴权失败 | `40101` | 设备状态显示异常并提示"设备状态接口认证失败" |

## 9. 测试与验收分工

完整流程和真机验收由项目负责人做，开发侧不连真实设备。开发侧只写后端核心链路的自动化测试。

| 位置 | 覆盖 |
| --- | --- |
| `device-gateway/tests/test_envelope.py` | 统一包络；各业务码对应的 HTTP 状态 |
| `device-gateway/tests/test_tasks.py` | 任务状态流转、幂等、忙时拒绝、停止、重启后标失败、到期清理 |
| `device-gateway/tests/test_loader.py` | 扫描与实例化设备包；坏包不影响其它设备；配置校验失败时启动报错 |
| `device-gateway/tests/test_routes.py` | 标准接口路由；鉴权；设备清单与健康检查 |
| `device-gateway/tests/test_conformance.py` | 标准一致性测试：把标准第 6 章 L0 自检清单写成用例，对模拟模式加载的设备包逐条验证 |
| `device-gateway/devices/raman/tests/` | 用假的厂商 HTTP 服务验证三个任务类型的请求与返回映射；端口探测；模拟实现 |
| `backend/tests/test_gateway_sync.py` | 发现同步的注册、更新、注销；网关不可达时保留清单；未配置地址时不工作 |
| `backend/tests/test_device_task_routes.py` | 通用任务接口：成功、设备不存在、无权限、任务失败、超时 |
| `backend/tests/test_gateway_end_to_end.py` | 端到端：在回环端口上以模拟模式启动网关，平台经网关下发 Raman 任务并取回结果 |

- 标准一致性测试只依赖设备包的契约。以后每台新设备包都以模拟模式过一遍这套测试。
- 网关的测试在 `device-gateway/` 目录下运行：`conda run -n SpecLabOS python -m pytest -q`。
- 开发侧每完成一个阶段只做三项检查：网关测试通过，后端全量测试通过，前端构建通过。

## 10. 后续设备的迁移手册

写进网关的 README，每台设备固定六步：

1. 复制设备包模板，把现有设备模块里的厂商调用搬进设备包，一个动作一个任务类型。
2. 写模拟实现和包内测试，过标准一致性测试。
3. 在网关配置里加上实例，先设 `sim: true` 自测，再改成真实地址。
4. 重启网关，确认平台设备列表里这台设备来自网关。
5. 删除平台里对应的设备模块、探活分支和接口配置，调整注册表计数测试。
6. 真机验收：设备状态、画布编排下发、运行详情。

树脂工作站的三台实例和三个工站设备各自共用一个设备包，只有实例配置不同。

## 11. 兼容性

- 未迁移的 11 台设备行为不变，仍由平台内置模块执行。
- Raman 迁移后能力键从 `raman.capture` 这类变成 `raman.task_create` 这类标准能力键。迁移前为 Raman 保存的画布模板会标"待复核"并被拦下下发，需要重新编排；即编即跑的旧步骤同样要重写。画布功能尚未发布，实际影响很小。
- 设备标识、名称、分类、设备类型都不变，设备权限、设备图片、模板里的设备引用不受影响。
- 平台不配置网关地址时，这次的平台侧改动都不生效。

## 12. 交付顺序、分支与版本

交付顺序：

1. 网关框架：包络、设备包契约、任务管理、账本、加载与路由，连同框架测试和标准一致性测试。
2. Raman 设备包与模拟实现。
3. 平台侧：设备发现同步、通用任务接口。
4. Raman 切换：平台清理专属代码，前端对焦按钮改接口，端到端测试。
5. 文档：网关 README、根 README 的设备网关一节。

分支：就在 `feature/device-canvas-workflow` 上继续提交，与画布编排一起合入 `develop`（项目负责人 2026-12-11 决定，不另切分支）。功能分支上不改版本号；合入 `develop` 时按语义化版本升次版本号，并同步侧边栏的版本文字。

## 13. 不在本次范围

- 其余 11 台设备的迁移，按第 10 节的手册逐台进行。
- 耗时任务的暂停与继续、事件回调、方法模板、任务删除、设备内排队。
- Raman 的"采集并等待结果"业务级任务。
- 设备配置的在线管理界面。
- 多网关、多站点：一个平台只对接一个网关。
- SmartAccess。
- 把平台的状态巡检、设备锁等机制迁到网关。

## 14. 验收标准

以下由项目负责人在能连 Raman 真机的环境里验收。

1. **发现**：网关以真机配置启动，重启后端后，设备列表里 Raman 的名称、分类、排序与迁移前一致。
2. **状态**：设备服务开着时显示空闲，关掉设备服务后显示离线并带原因。
3. **编排**：画布选 Raman，节点库的"任务"组里有采集、镜头对焦、查询结果三个节点。拖"采集"填参数，保存模板，下发后在运行详情里看到厂商返回。
4. **对焦**：采集表单的「镜头对焦」按钮可用，返回与迁移前相同的厂商响应。
5. **可靠性**：任务执行中途重启网关，该任务被标为失败并注明"网关重启，任务被中断"，平台侧步骤失败并写明原因。
6. **容错**：停掉网关后，平台里 Raman 变为离线，模板列表仍能打开；网关恢复后一分钟内状态恢复。
7. **只动网关就能加设备**：复制设备包模板做一台模拟设备，加一条实例配置，只重启网关，一分钟内它出现在设备列表和选设备窗口里。
8. **回归**：其余 11 台设备的行为不变；后端全量测试通过，网关测试通过，前端构建通过。

界面走查要点：设备监控页的 Raman 行；画布节点库与任务表单；采集表单的对焦按钮；任务运行列表与运行详情。

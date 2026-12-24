# SpecLabOS

SpecLabOS 用于统一管理实验设备、工作流编排与任务运行。

## 本地运行

1. 创建并激活环境

```powershell
conda create -n SpecLabOS python=3.12 -y
conda activate SpecLabOS
```

如果你当前沿用旧项目环境，也可以继续使用已有的 `alabos` 环境；两者任选其一，但需确保 `backend/requirements.txt` 与前端依赖都已安装。

2. 安装后端依赖

```powershell
cd E:\xx_project\SpecLabOS\backend
pip install -r requirements.txt
```

3. 启动后端服务

```powershell
cd E:\xx_project\SpecLabOS\backend
uvicorn main:app --reload
# 或者
uvicorn main:app --host 0.0.0.0 --port 8010
```

4. 安装并启动前端

```powershell
cd E:\xx_project\SpecLabOS\frontend
npm install
npm run dev
```

## 当前接口状态

- 工作流模板与画布：
  - `GET /api/workflow-templates`（API 模板与 SmartAccess 模板的统一列表）
  - `GET`、`DELETE /api/workflow-templates/{template_id}/versions/{template_version}`
  - `POST /api/workflow-canvas/validate`、`POST /api/workflow-canvas/save`
  - `GET /api/devices/{device_key}/catalog`（设备能力目录）
  - `POST /api/canvas-agent/compose`（Agent 编排：按自然语言描述生成画布 JSON）
- 任务：
  - `GET`、`POST /api/workflow-runs`（列表；基于模板创建运行）
  - `GET /api/workflow-runs/{run_id}`
  - `POST /api/workflow-runs/{run_id}/data-bindings`、`DELETE /api/workflow-runs/{run_id}/data-bindings/{file_id}`
  - `POST /api/devices/{device_key}/tasks/run`（同步执行一个任务到结束，界面上的按钮用）
- 其它：`GET /api/devices`、`GET /api/logs`、`POST /api/workflows`（即编即跑的旧接口，保留）

## 账号登录

平台登录走 AI4MS 统一认证，签发的是 SpecLabOS 自己的令牌；前端把令牌存在 sessionStorage，请求带 `Authorization: Bearer <token>`。

- 统一门户账号：`POST /api/v1/auth/login`（用户名 + 密码）、`POST /api/v1/auth/register`（邀请码注册）、`GET /api/v1/auth/me`（当前登录状态）；从 AI4MS 门户带 token 跳转进来时自动免登录。
- OpenEVA 账号：`POST /api/v1/auth/plane-login`，请求体 `{"email": "...", "password": "..."}`，成功返回的 `code` / `message` / `data` 与 `/api/v1/auth/login` 完全一致（`data.token` + `data.user`），SmartAccess 可以复用同一套处理。

### OpenEVA 账号登录

用 OpenEVA（plane）账号的邮箱 + 密码直接登录，不需要另申请 AI4MS 账号。后端先向 OpenEVA 验证密码，再为这个 plane 身份在 AI4MS 用户库里准备一个临时账号（首次登录自动创建，之后复用），最后签发 SpecLabOS 令牌。

- 验证流程：OpenEVA 没有面向服务端的 JSON 密码校验接口，后端用同一个 cookie jar 走三步 —— `GET {base}/auth/get-csrf-token/` 取 CSRF token → `POST {base}/auth/sign-in/` 提交表单（不跟随重定向）→ `GET {base}/api/users/me/` 读取 plane 用户 ID 与显示名。
- 失败状态码：邮箱或密码错误 401、账号已禁用 401、尝试过于频繁 429、OpenEVA 已禁用密码登录 403、OpenEVA 未完成初始化 503、未配置 OpenEVA 地址 503、OpenEVA 不可达或响应异常 502。
- 临时账号：按 plane 用户 ID 查找（用户文档上的 `external_provider=plane`、`external_id=<plane 用户 ID>`），有就复用并更新登录时间，没有才新建；密码是随机串的哈希，不能用密码登录这个账号；角色 `user`，机构默认 `OpenEVA用户`。
- 用户名：优先取显示名里的 ASCII 可读字符（去掉 `[^0-9A-Za-z._-]`、首尾去 `._-`、截 32 位），取不到用 `plane_` + 显示名，再取不到用 `plane_` + plane 用户 ID 前 12 位；重名时加 `sha256(plane 用户 ID)` 前 6 位后缀，仍冲突再加 `-2 … -19`。
- 不按邮箱匹配已有的 AI4MS 账号：即使邮箱相同也会新建临时账号，避免账号串号。
- 登录页入口：登录卡片顶部两个页签「统一门户账号 / OpenEVA 账号」，页面内切换；OpenEVA 页签只有邮箱 + 密码，切换页签时保留已填内容并清掉上一次的报错提示。
- 注意：OpenEVA 侧按出口 IP 限流（缺省约 10 次/分钟/IP），本方所有用户共享这份配额。

`config.yaml` 里的 `plane` 配置（同名环境变量可覆盖，环境变量只在非空时生效）：

- `plane.base_url` / `PLANE_BASE_URL`：OpenEVA 实例地址，默认 `https://openeva.xmuzc.com`；置空表示不启用 OpenEVA 账号登录，接口返回 503。
- `plane.auth_base_url` / `PLANE_AUTH_BASE_URL`：登录验证地址，留空时回落到 `base_url`。
- `plane.request_timeout_seconds` / `PLANE_REQUEST_TIMEOUT_SECONDS`：普通接口超时秒数，默认 3.0；登录链路要跑高迭代哈希和两次跳转，超时取 `max(10, 该值)`。
- `plane.default_organization` / `PLANE_DEFAULT_ORGANIZATION`：临时账号的默认机构，默认 `OpenEVA用户`。

## SmartAccess 接入

SpecLabOS 接收 SmartAccess 桌面端发布的 workflow 模板，并发起远程运行任务。SmartAccess 模板与 API 接入设备的模板一起，在前端「工作流中心 → 工作流模板」页统一管理；下发后的任务统一在「任务中心 → 任务运行」页查看。

- 模板发布接口：`POST /api/smartaccess/templates/publish`
- 设备图片上传接口：`POST /api/smartaccess/device-images`（multipart：`file` + `source_device_id`）
- 视图截图上传接口：`POST /api/smartaccess/devices/{device_id}/view-images`（multipart：`file` + `view_id` + `anchors_revision`）
- 模板查看入口：前端「工作流中心 → 工作流模板」页
- 运行状态回传：`POST /api/smartaccess/runs/{run_id}/events`
- RabbitMQ exchange：`smartaccess.commands`
- RabbitMQ routing key：`device.{smartaccess_node_id}.run.requested`
- 设备队列建议：`smartaccess.device.{smartaccess_node_id}.commands`

`config.yaml` 中配置 `smartaccess.api_token` 后，SmartAccess HTTP 接口会要求请求携带 `Authorization: Bearer <token>`。平台发起运行时，后端创建 `smartaccess_runs` 记录，并通过 RabbitMQ 把任务投递给指定 `smartaccess_node_id` 的 SmartAccess worker。

`smartaccess_node_id` 表示安装并运行 SmartAccess worker 的执行端电脑 ID；`target_device_id` 表示该电脑控制的目标设备或目标软件，例如 `vpn软件`、`weixin`。任务运行列表中的“目标设备”展示 `target_device_id`，“执行端”展示 `smartaccess_node_id`。

SmartAccess 桌面端可在设备接入页为每台设备选择展示图片，点「发布」时连同锚点配置一起上传；展示图在设备监控页的 SmartAccess 设备行展示。发布时还会把每个视图的校准截图（与锚点区域同一参考系的画面）一并上传，画布编排时点视图旁的预览按钮即可看到截图和锚点框的位置，直接在图上点选锚点。

执行端上传的展示图与视图截图存放在 MinIO（与 SmartDataHub 共用 bucket，放在 `smartaccess/device-images/`、`smartaccess/view-images/` 前缀下，不登记为数据资产），元数据存 MongoDB，经 `GET /api/device-images/{存储名}?v={内容哈希}` 读出；升级前已落在 `device_images.image_dir` 的旧图片在对象缺失时仍回退读取。`device_images.image_dir` 现在只用于内置设备类型图。

### 画布编排（云端创建工作流）

工作流模板页的「新建工作流」入口先选设备，选 SmartAccess 接入的设备后进入全屏画板，用拖拽方式编排工作流：

- 画板基于 React Flow，节点即动作（单击 / 双击 / 右键单击 / 输入 / 快捷键 / 回车 / OCR / 等待），连线为单链结构（每个节点一入一出）；点击节点卡片展开参数表单，再次点击收纳。
- 新建第一步选择设备：只有发布过锚点配置的 SmartAccess 设备可选（站端发布设备时会把 `anchors.yaml` 一并上传）。
- 节点表单里选好视图后，点视图旁的预览按钮可查看该视图的校准截图：该视图下的锚点按区域叠加成框，当前选中的锚点高亮，点截图里的框或右侧列表即可切换锚点（只读查看时仅展示）。
- 保存前先本地校验，再调 `POST /api/smartaccess/canvas/validate` 按设备锚点校验；模板按 `source=web` 保存为云端模板，默认保存为新版本；编辑已有版本时可切换为「覆盖当前版本」，覆盖后站端刷新模板索引会重新拉取，站端发布的模板不能被云端覆盖。
- 站端模板在平台上只读查看，可「另存为云端副本」继续编辑；含画布无法表达字段的模板禁用另存。
- 云端模板经既有的 `create_run` 下发；SmartAccess 站端会自动拉取云端模板内容到本地（`workspace/templates_cloud/`），按本机锚点校验后可直接在模板页运行，消费任务前同样有校验闸（模板过期、锚点配置缺失、锚点不匹配均拒绝并回传）。

## API 接入设备的画布编排

### 设备工作流画布（API 接入设备）

API 接入的设备也能用画布编排：选一台设备，把它的能力拖成一条线、配好参数，保存为带版本的工作流模板，再从模板下发运行。

- 入口：工作流中心「新建工作流」，选设备窗口里「API 接入」和「SmartAccess 接入」都能选。
- 节点库按设备的能力目录生成：历史接口设备是一组「设备能力」；标准接口设备分任务、控制、查询三组，每个任务类型一个节点。两种设备都另有一个「等待」节点。
- 节点的步骤编号就是步骤 ID（如 `step-3`），固定不变。参数值可以引用前面步骤的结果，写法是 `${step-3.task_id}`，字符串和数字输入框旁有「引用」按钮。
- 参数里写 `{input}` 的，下发时弹窗填写。
- 保存规则与 SmartAccess 画布相同：默认保存为新版本，旧版本保留；编辑已有版本时可切换为「覆盖当前版本」，历史运行保留步骤快照不受影响。设备能力目录变了，模板在列表里标「待复核」；下发前会按设备当前的能力目录复核，模板引用的能力已失效时会被拦下。
- 任务节点默认等到设备任务完成再继续，可设轮询间隔、最长等待与超时后是否停止任务。
- 「启动任务」「查询任务状态」等控制、查询节点不会自动拿到前面任务节点创建的任务 ID，要把「下发任务」节点设成「创建后立即启动 = 否、等到任务完成 = 否」，再在这些节点的 `task_id` 参数旁点「引用」选前一步（生成 `${step-1.task_id}`）。写死任务 ID 会在下次运行时报「任务不存在」或「任务已是终态，不能启动」。
- 演示模板：模板页「载入演示模板」基于演示设备（见「内置设备网关」）生成一条走完「下发（仅创建）→ 查询 → 启动 → 等待 → 查询 → 取结果 → 导出报告 → 取文件」的模板，用来调试与演示标准任务生命周期；重复载入时同版本覆盖。

### 多工站调度（前端原型）

多个设备工站带 AGV 小车联动时，用「多工站调度」编排：父图按单链顺序串起设备工站、AGV 转运、仓库、等待与人工确认；每个设备工站是一个子图，右键、双击或点卡片上的「进入子图」，就用单设备工作流画板编排该工站内部的流程，也可以直接导入该设备已保存的单设备模板。

- 入口：工作流中心 → 多工站调度。列表页可新建、编辑、查看、删除，并能一键载入演示模板。
- AGV 转运节点：转运动作、起点与终点（默认取链上相邻的工站或仓库）、AGV 归属、样品与载具编号、超时处理，另留一个「厂商扩展参数」给对接具体 AGV 厂商时填写。
- 仓库节点：小车不只在设备之间转运，也会去仓库取物料或把物料送去仓库。仓库节点放在 AGV 转运节点前面表示来仓库取物料，放在后面表示送到仓库。仓库的出入库接口后续对接，对接前含仓库的转运只能模拟演练。
- 模拟演练：按父图顺序高亮正在执行、等待中、已完成的节点，并输出演练日志，人工确认节点会停下来等点「确认继续」。演练不调用任何设备或 AGV 接口。
- AGV 真实下发：新建流程时先选**工站群**（后端 `config/station_groups.yaml` 里配置，样例见 `config/station_groups.example.yaml`），父图里的设备工站只能从群里选。AGV 节点里点「真实下发这一步」，平台把起终点的工站名称发给调度系统（已对接中科新松），并在节点上跟踪转运进度：已受理 → 已到取料点 → 已取料 → 已到放料点 → 已送达。
- 工站位置不用平台维护：调度系统按工站名称找到位置，工站群里只需要写清楚有哪些工站、工站在调度系统里登记的名称、小车与调度系统地址。
- 没有真实小车时可以用模拟调度系统联调：`cd backend && conda run -n SpecLabOS python -m mock_devices.xinsong_scheduler --port 9999 --callback http://127.0.0.1:8010/api/agv/callbacks/lab_a`。
- 原型阶段流程保存在当前浏览器；设备列表、能力目录与单设备模板读取的是真实接口。设计与数据结构见 [docs/superpowers/specs/2026-12-13-multi-station-orchestration-prototype.md](docs/superpowers/specs/2026-12-13-multi-station-orchestration-prototype.md)，AGV 接入见 [docs/superpowers/specs/2026-12-14-agv-transport-integration.md](docs/superpowers/specs/2026-12-14-agv-transport-integration.md)。

### Agent 编排（自然语言生成工作流）

画布右上角的「Agent 编排」按钮打开右侧对话抽屉，用一句话描述流程，大模型按当前画布可用的资源生成工作流并直接铺到画布上；之后可以继续对话做增量修改，比如「把等待改成 60 秒」「核磁后面再加一步 AGV 送到拉曼」。

- 可用范围：设备工作流画布（API 接入设备）、SmartAccess 画板、多工站调度的父图，以及进入工站后的单设备子图。SmartAccess 工站的子流程引用的是站端模板，不支持 Agent 编排。
- 大模型只能从当前画布的可用清单里选：单设备画布是设备能力目录里的能力与任务类型，多工站父图是工站群里的工站，SmartAccess 画板是设备锚点。匹配不到的能力、工站会留空并在对话里提示，画布上会照常标红。
- 生成结果是整图替换：单设备画布按顺序生成 `step-1、step-2…`，多工站父图里换了设备的工站会丢掉原来的子流程，没换设备的工站保留子流程。
- 多轮对话带上历史消息与当前画布，每轮返回的都是完整步骤；对话里保留每轮的步骤预览，可以回头「重新应用」某一轮的结果。
- 大模型接口复用 `config.yaml` 里的 `llm`（OpenAI 兼容的 `chat/completions`），需要配置 `base_url`、`api_key` 与 `model`；模拟演练进行中只生成不改画布。
- 接口：`POST /api/canvas-agent/compose`，入参 `canvas_type`（`device` / `multi_station` / `smartaccess`）、`messages`、`current_graph`、`context`，返回 `reply`、`graph`、`steps_summary`、`warnings`。

### 标准接口设备接入

按《实验室设备接入 API 标准》（SLS-PR-01，正文在 [SmartLabStandards](https://github.com/SynlysAI/SmartLabStandards/blob/main/protocols/device-access-api-standard.md) 仓库）实现的设备，只需要加一份配置，不用写设备模块。

设备自己没有实现这套标准时，走设备网关：网关把每台设备包成标准接口，平台只认标准接口，见下面的「设备网关」一节。

1. 复制 `backend/app/device_integrations/_standard_api_template/device.yaml` 到 `backend/app/device_integrations/<设备目录>/device.yaml`，填好 `vendor`、`category` 和实例信息。
2. 设备的真实地址放在不入库的 `config/devices.yaml` 里（`devices.items.<设备ID>.endpoints.base_url`），令牌放在环境变量里，变量名写在 `auth_token_env`。
3. 重启后端，设备出现在选设备窗口，平台会按 vendor 自动登记一组标准能力（`task_create`、`task_status`、`task_results` 等）。同一个 `vendor` 可以对应多台设备，各台设备的 `category` 可以不同。

开发自测可以用模拟标准设备（不随主服务启动）：

```powershell
cd backend
conda run -n SpecLabOS python -m mock_devices.standard_device --port 8021
```

## 任务中心

「任务中心 → 任务运行」页列出 API 接入与 SmartAccess 接入发起的所有运行，点进运行详情查看流程进度、步骤明细、事件摘要与数据结果。

- 流程进度管线：页面顶部按步骤顺序展示节点状态，已完成打勾、运行中旋转并显示已运行时长、等待为虚线盘、失败红叉、取消灰横线；连线随进度变绿，指向运行中节点时流动。步骤多时先自动压缩间距，再多转横向滚动。
- 悬浮节点查看摘要（状态、说明、开始/结束时间、失败原因）；点击节点高亮并定位到下方步骤明细，步骤明细里可查看参数与响应。
- 自动刷新：未到终态（成功 / 失败 / 取消）的运行每 5 秒静默刷新，页面切到后台时暂停，到终态自动停止；也可手动点「刷新详情」。
- 事件摘要抽屉按时间列出运行事件；数据结果区分已绑定与建议关联的数据文件，确认后一键归入本次任务。

## 内置设备网关

没按《实验室设备接入 API 标准》实现的设备，由内置设备网关（`backend/app/device_gateway/`）统一封装成标准接口并在后端进程内直连运行。原有全部 12 台 API 接入设备（Raman、NMR、PI、GPC、IR、LCMS、Resin×3、Metal/Cat/Micro 工位）均已迁入设备包，一台设备一个目录，新增设备只动设备包与配置，不改平台核心代码。

- 配置：按 `config/gateway.example.yaml` 复制生成不入库的 `config/gateway.yaml`，填写各台设备的模拟开关与厂商地址；重启 SpecLabOS 后端即自动加载，不需要单独启动网关进程。
- 任务账本：SQLite 账本默认存于 `data/gateway.sqlite3`，支持幂等、每设备串行执行、重启恢复中断任务与到期自动清理。
- 界面直调：界面上的按钮（如采集表单的「镜头对焦」）通过平台的 `POST /api/devices/{device_key}/tasks/run` 同步执行设备任务。
- 演示设备包：`devices/demo/` 是一台纯模拟的标准设备（设备类型 `DemoAnalyzer`，实例 `demo_01`），不连硬件、不需要厂商地址，有瞬时任务「测量」、带进度且可停止的「长时间运行」、「必然失败」与带结果文件的「导出报告」四种任务类型，用来调试与演示标准任务生命周期。

编写新设备包的详细说明见 [backend/app/device_gateway/README.md](backend/app/device_gateway/README.md)。

## SmartDataHub 数据入库

SpecLabOS 当前也集成了 SmartDataHub 的数据接收能力，用于接收设备端 Collector 上报的文件，并写入 MinIO 和 MongoDB。

### 接口

- 文件上传：`POST /api/data/ingest/files`
- 资产列表：`GET /api/data/assets`（支持 `keyword`、`device_id`、`collector_id`、`data_type`、`asset_kind` 筛选，以及 `ingested_start`、`ingested_end` 入库时间范围筛选，取值为 ISO 8601 时间，含边界）
- 资产文件列表：`GET /api/data/assets/{asset_id}/files`
- 文件下载：`GET /api/data/files/{file_id}/download`
- 资产下载：`GET /api/data/assets/{asset_id}/download`（资产下只有一个文件时直接返回原文件，多个文件打包 zip）
- 资产批量下载：`POST /api/data/assets/batch-download`（请求体 `{"asset_ids": ["...", "..."]}`，把 1~500 个资产打包为一个 zip，每个资产占压缩包内一个顶层目录，重名资产目录会追加资产 ID 区分；任一资产不存在时整体返回 404）
- 文件删除：`DELETE /api/data/files/{file_id}`
- 资产删除：`DELETE /api/data/assets/{asset_id}`

### 下载与删除权限

- 下载：登录用户均可下载资产和文件；数据中心页面支持勾选多个资产批量打包下载，并支持按入库时间范围筛选资产。
- 删除：管理员或对文件/资产所属设备有编辑（control）权限的用户可删除，为物理删除，删除后不可恢复；列表接口返回 `can_delete` 标记供前端控制按钮显隐。

### 存储结构

MongoDB 使用两个集合：

- `data_assets`：资产主记录，表示一个结果目录或一个单文件资产。
- `data_asset_files`：文件明细记录，表示资产下的每个具体文件。

### ID 规则

当前资产和文件主键使用确定性 UUID 生成，避免同名目录冲突。

- `asset_key = device_id:data_type:asset_group_id`
- `asset_id = uuid5(namespace, asset_key)`
- `file_key = asset_key:relative_path`
- `file_id = uuid5(namespace, file_key)`

其中：

- `asset_group_id` 是业务上的结果目录名或文件名，例如 `sample_005`。
- `relative_path` 是文件在结果目录内的相对路径，例如 `pdata/1/1r`。

### 数据含义

- `data_assets`：保存资产汇总信息，例如 `file_count`、`total_size`、`storage_prefix`、`upload_status`。
- `data_asset_files`：保存每个文件的详细信息，例如 `relative_path`、`file_hash`、`storage_key`、`storage_uri`。

对于目录型结果，`data_assets` 代表整个结果目录，`data_asset_files` 代表目录中的每个文件。

### MinIO 规则

目录型资产会按原目录结构上传到 MinIO，不做 zip 压缩。对象 key 形如：

```text
data-assets/{device_id}/{data_type}/{yyyy}/{mm}/{dd}/{root_name}/{relative_path}
```

如果是单文件资产，则不会附加根目录名。

### Collector 协作方式

Collector 监听设备端目录并上报文件内容，SpecLabOS 负责：

- 接收上传文件
- 写入 MinIO
- 更新 MongoDB 主记录和文件明细
- 提供资产列表和文件列表查询接口

## 基础验证

后端测试：

```powershell
cd E:\xx_project\SpecLabOS\backend
pytest -v
```

前端构建：

```powershell
cd E:\xx_project\SpecLabOS\frontend
npm run build
```

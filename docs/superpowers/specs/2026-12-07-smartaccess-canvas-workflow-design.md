# SmartAccess 工作流画布编排与模板统一：设计

> 日期：2026-12-07
> 分支：SpecLabOS 与 SmartAccess 各自基于 `develop` 新建 `feature/workflow-orchestration`
> 站端改动的设计见 SmartAccess 仓库 `docs/superpowers/specs/2026-12-07-smartaccess-canvas-workflow-design.md`；跨仓库契约以本文 §5 为准。

## 1. 目标

在 SpecLabOS 上用画布自由编排 SmartAccess 工作流并下发执行，不再局限于站端发布的固定模板。同时让 SmartAccess 站端把设备锚点配置发布上来，并能拉取、运行云端创建的模板。

成功标准：

1. 站端在设备接入页点「发布」后，平台上能读到该设备的锚点配置。
2. 在平台上选一台已发布锚点的 SmartAccess 设备，拖出动作节点、连成一条线、配好参数、保存为模板，再下发；站端校验通过并真实执行，运行详情逐步更新。
3. 云端创建的模板在站端自动出现，与本机锚点校验通过后可以直接在站端运行。
4. 工作流引用了本机不存在的锚点时，站端在执行前拒绝，平台上能看到原因。

## 2. 已确定的决策

| 议题 | 决定 |
| --- | --- |
| 入口 | 模板留在「工作流中心 → SmartAccess 模板」页，加「新建」按钮；任务中心的「SmartAccess 任务」保持只读运行记录 |
| 数据模型 | 不新建实体。画布编排的结果就是模板，用模板记录的 `source` 区分云端创建与站端发布 |
| 转换位置 | 平台后端把画布确定性转换成工作流快照存进模板；下发复用现有 `create_run` |
| 连线 | 只允许一条线 |
| 节点库 | 按动作分组 |
| 参数配置 | 选中节点时在节点内配置全部参数；递增规则进二级弹窗 |
| 画布技术 | React Flow（`@xyflow/react`），表单用 antd |
| 站端拉取 | 自动拉取云端模板内容，校验通过后可在站端运行 |
| 测试 | 只给核心链路写自动化测试，前端手工验证 |

## 3. 名词

- **锚点配置**：SmartAccess 站端的一台设备（`AnchorsContract`）：设备 ID、窗口签名、视图、每个视图下的锚点（动作区、观测区、执行前预检）、异常弹窗规则。
- **模板**：一个可下发的工作流版本，由「模板 ID + 版本 + 执行端」唯一确定。
- **站端模板**：SmartAccess 桌面端工作流页发布上来的模板，`source = smartaccess`。
- **云端模板**：在 SpecLabOS 画布上编排并保存的模板，`source = web`。
- **画布 JSON**：画板的持久化格式，保存节点、连线、坐标。

## 4. 总体架构与数据流

```text
① 设备发布   SA 设备接入页「发布」──▶ 设备信息 + 锚点配置 + 锚点版本 ──▶ smartaccess_devices
② 画布编排   浏览器 ──▶ POST canvas/validate（即时反馈）
             浏览器 ──▶ POST canvas/save（校验 + 转换 + 存模板，source = web）
③ 下发       模板页抽屉 ──▶ POST /runs（不变）──▶ MQ run.requested ──▶ SA 校验闸 ──▶ 执行 ──▶ 事件回传（不变）
④ 站端拉取   SA 刷新模板索引 ──▶ 新增或有更新的云端模板下载内容 ──▶ 按本机锚点校验 ──▶ 模板页可「运行」
```

①是②③④的前提：画布靠①发布的锚点配置提供视图与锚点选项并做校验；③④都消费②存下来的模板。

## 5. 数据契约

### 5.1 设备发布

扩展 `POST /api/smartaccess/devices/sync`，在现有五个字段上新增两个，向后兼容：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `device_id` | string | 设备 ID，现有 |
| `node_id` | string | 执行端 ID，现有 |
| `name` | string | 名称，现有 |
| `window_title` | string | 窗口标题，现有 |
| `published_by` | string | 发布人，现有 |
| `anchors_revision` | string | 新增。锚点配置规范化 JSON（键排序、无多余空白、UTF-8）的 SHA-256，格式 `sha256:<hex>` |
| `anchors` | object | 新增。锚点配置全量：`profile_id`、`window_signature`、`views`（每个含 `view_id` 与 `anchors`）、顶层 `anchors`、`exception_rules` |

旧版站端不带这两个字段：平台不改动已有锚点数据；从未收到过锚点的设备，画布提示「未发布锚点配置，请在站端重新发布」。

### 5.2 模板记录

扩展 `smartaccess_templates`，全部为可选字段：

| 字段 | 说明 |
| --- | --- |
| `source` | 已有字段。`smartaccess` = 站端发布（现有值不变），`web` = 云端创建 |
| `layout` | 画布 JSON，仅云端模板有 |
| `remark` | 版本备注 |
| `anchors_revision` | 创建时引用的设备锚点版本 |
| `created_by` | 创建人 |

云端模板的版本默认不可覆盖：同一「模板 ID + 版本 + 执行端」已存在时保存失败。2026-12-15 补充：保存请求带 `overwrite=true` 时原地覆盖云端创建的版本（保留首次发布人与时间，刷新 `updated_at` 让站端重新拉取），站端发布的模板仍不能被云端覆盖。

### 5.3 画布 JSON

```json
{
  "format": "sa-canvas/v1",
  "device_id": "氟基-2236实验室-元能极片电阻仪-01",
  "nodes": [
    { "id": "n1", "type": "start", "position": { "x": 0, "y": 0 } },
    { "id": "n2", "type": "click", "position": { "x": 300, "y": 0 },
      "data": { "viewId": "main", "anchorId": "开始按钮", "waitSeconds": 1, "requiresConfirmation": false } },
    { "id": "n3", "type": "type", "position": { "x": 600, "y": 0 },
      "data": { "viewId": "main", "anchorId": "样品编号", "value": "{input}", "inputMode": "free",
                "waitSeconds": 1, "requiresConfirmation": false } },
    { "id": "n4", "type": "ocr", "position": { "x": 900, "y": 0 },
      "data": { "viewId": "main", "anchorId": "状态栏", "matchMode": "contains", "expectedText": "Running",
                "timeoutSeconds": 10, "pollIntervalSeconds": 0.5, "waitSeconds": 0, "requiresConfirmation": false } },
    { "id": "n5", "type": "end", "position": { "x": 1200, "y": 0 } }
  ],
  "edges": [ { "id": "e1", "source": "n1", "target": "n2" } ]
}
```

节点类型即动作：`start`、`end`、`click`、`double_click`、`right_click`、`type`、`hotkey`、`press_enter`、`ocr`、`wait`。节点 ID 在一张画布内唯一；坐标为画布像素。

### 5.4 画布字段与工作流契约的映射

| 画布字段 | 工作流契约字段 | 适用动作 | 默认值 |
| --- | --- | --- | --- |
| `viewId` | `view_id` | 除 `wait` 与起止节点 | `main` |
| `anchorId` | `anchor_id` | 同上 | 必填 |
| `value` | `value` | `type` 填文本，`hotkey` 填快捷键 | `type`、`hotkey` 必填；`type` 可含 `{input}`、`{date}` |
| `inputMode` | `input_mode` | `type` | `free` |
| `incrementRule` | `increment_rule` | `type` 且 `inputMode = incrementing` | 站端默认规则 |
| `matchMode` | `match_mode` | `ocr` | `not_empty` |
| `expectedText` | `expected_text` | `ocr` | `matchMode` 为 `contains`、`equals`、`regex` 时必填 |
| `expectedCandidates` | `expected_candidates` | `ocr` | `[]` |
| `timeoutSeconds` | `timeout_seconds` | `ocr` | 10 |
| `pollIntervalSeconds` | `poll_interval_seconds` | `ocr` | 0.5 |
| `waitSeconds` | `wait_seconds` | 全部动作节点；`wait` 必填且大于 0，其余表示动作后等待 | 1 |
| `requiresConfirmation` | `requires_confirmation` | 全部动作节点 | `false` |

生成的工作流字典与站端发布的模板同形：

- 步骤 ID 按链路顺序编为 `step_1..N`，起止节点不生成步骤。
- `wait` 步骤不带锚点：`anchor_id` 为 `null`，`view_id` 为 `main`。
- 与动作无关的字段不写入：非 `ocr` 步骤不带匹配相关字段；非 `type` 步骤不带 `input_mode`、`increment_rule`。
- 元数据：`workflow_id` = 模板 ID，`anchor_profile` = 设备 ID，`author` = 创建人用户名，`lifecycle_state` = `Published`，并带 `template_id`、`template_version`。

### 5.5 下发消息

`run.requested` 消息形状不变，云端模板与站端模板经 `create_run` 发出的 `workflow` 同形。新增一个可选字段：

| 字段 | 说明 |
| --- | --- |
| `expires_at` | 带时区的 ISO 8601。平台按排队超时（`queued_timeout_seconds`，现为 30 分钟）计算。站端收到已过期的消息不执行。旧版站端忽略该字段 |

运行记录新增 `template_source`，取模板的 `source`，运行列表与详情返回该字段。

## 6. SpecLabOS 后端

### 6.1 设备锚点：存储与读取

- `SmartAccessDeviceSyncRequest` 增加 `anchors_revision: str = ""`、`anchors: dict | None = None`。
- `SmartAccessDeviceRepository.upsert_device` 增加同名参数。`anchors` 为 `None` 时不改动库里的锚点字段；不为 `None` 时写入 `anchors`、`anchors_revision`、`anchors_updated_at`。
- 新增接口：

| 接口 | 返回 |
| --- | --- |
| `GET /api/smartaccess/devices` | `items`：`device_id`、`node_id`、`name`、`window_title`、`anchors_revision`、`anchors_updated_at`、`updated_at`、`published_by` |
| `GET /api/smartaccess/devices/{device_id}` | 上述字段加 `anchors`；不存在返回 404 |

### 6.2 画布服务

新模块 `backend/app/services/smartaccess_canvas_service.py`，校验与转换都是纯函数：

| 函数 | 行为 |
| --- | --- |
| `chain_order(graph)` | 从 `start` 沿边走到 `end`，返回动作节点序列；不满足单链时抛错并指出节点 |
| `validate_graph(graph, device)` | 先做单链判定，不满足时返回对应问题，不再继续检查锚点与字段；满足时返回 `issues`（`node_id`、`field`、`message`）与 `warnings` |
| `graph_to_workflow(graph, template_id, version, author)` | 按 §5.4 生成工作流字典 |
| `next_version(version)` | 三段数字版本升补丁号；否则在末尾追加 `.1` |

`validate_graph` 的规则：

- **单链**：恰好一个 `start`、一个 `end`；`start` 只有一条出边，`end` 只有一条入边；每个动作节点恰有一条入边和一条出边；从 `start` 出发能经过全部节点到达 `end`；不存在其他边。
- **设备**：设备存在且已发布锚点配置。
- **锚点**：动作节点（`wait` 除外）的 `anchorId` 必填，且存在于所选视图的锚点列表中；视图必须存在。与站端 `validate_workflow_against_anchors` 的判定一致。
- **`wait`**：`waitSeconds` 大于 0。
- **`type`**：`value` 非空；`inputMode` 取 `free` 或 `incrementing`。
- **`hotkey`**：`value` 非空。
- **`ocr`**：`matchMode` 取 `contains`、`equals`、`regex`、`not_empty`、`none`；取前三者时 `expectedText` 必填，`expectedCandidates` 可选；`regex` 必须能编译。这一条与站端的判定保持一致，避免平台放行而站端拒绝。
- **`incrementRule`**：只允许包含 `pattern`、`start`、`width`、`sequence_key`、`date_format`、`min_value`、`max_value`、`cycle`；并且要与站端契约和站端运行时一致，问题记在 `incrementRule` 字段——`start` ≥ 0、`width` ≥ 1、`min_value` / `max_value` ≥ 0 且必须是整数；`sequence_key`、`date_format` 非空；`max_value` ≥ `min_value`（未填时取 `start`）；开启 `cycle` 必须有 `max_value`；`pattern` 必须包含 `{counter}`，占位符只能是 `device_id`、`author`、`date`、`counter`、`workflow_id`、`workflow_name`、`session`，计数占位符只能写成 `{counter}` 或 `{counter:03d}` 的形态。站端契约会直接拒绝不合法的规则，而占位符错误要到运行时才暴露——那时前序步骤已经在仪器软件上执行过。
- **数值**：`waitSeconds`、`timeoutSeconds` 不小于 0 且不大于 3600；`pollIntervalSeconds` 不小于 0.1。

读取锚点时，可用锚点 = `views` 中所选视图的 `anchors`；若 `views` 为空而顶层 `anchors` 非空，则顶层锚点视为属于 `main` 视图。

### 6.3 接口

| 接口 | 用途 |
| --- | --- |
| `POST /api/smartaccess/canvas/validate` | 请求：`device_id`、`graph`。返回 `ok`、`issues`、`warnings`。不落库 |
| `POST /api/smartaccess/canvas/save` | 请求：`template_id`、`template_version`、`device_id`、`name`、`remark`、`graph`。校验通过后转换并保存，返回模板详情 |
| `GET /api/smartaccess/templates`（现有） | 列表项增加 `source`、`remark`、`stale`；增加 `source` 过滤参数 |
| `GET /api/smartaccess/templates/{id}/versions/{ver}`（现有） | 详情增加 `source`、`remark`、`stale`、`layout` |
| `POST /api/smartaccess/runs`（现有） | 逻辑不变；消息带 `expires_at`，运行记录带 `template_source` |

保存规则：

- `template_id`：2 到 64 个字符，只允许中文、字母、数字、`-`、`_`，按整串匹配（不接受首尾换行等不可见字符）；`new` 是画板路由的保留字，不能用。站端会把它当目录名。
- `template_version`：1 到 32 个字符，只允许字母、数字、`.`、`-`、`_`，按整串匹配；不能是 `.`、`..`，也不能以 `.` 结尾——这类值在浏览器地址里会被规范化，记录存下来就管理不了。
- 画布 JSON 的 `device_id` 必须与请求的 `device_id` 一致，否则 400。
- 模板的 `source_device_id` 取设备的 `node_id`，`anchor_profile` 取设备 ID。
- 同「模板 ID + 版本 + 执行端」已存在时返回 409，响应体带 `next_version`。反向同样受保护：站端用「发布模板」接口提交同「模板 ID + 版本 + 执行端」时，若已有记录是云端创建的（`source = web`），返回 409，不覆盖；站端自己发布的模板仍按原有行为允许覆盖同一版本。
- 前端的保存窗口与递增规则弹窗用同样的规则做即时提示。OCR 匹配方式只提供 包含 / 完全相等 / 正则 / 非空 四项：站端会把「不判断」改写成「非空」，提供这个选项只会误导。
- `stale`：模板的 `anchors_revision` 与设备的 `anchors_revision` 都非空且不相等时为真。

### 6.4 权限

- 校验、查看设备锚点、查看模板：登录即可。
- 保存云端模板、下发：需要该设备的 control 权限，与现有 `create_run` 一致。管理员不受限。

### 6.5 兼容

- `source` 多一个取值 `web`，存量记录保持 `smartaccess`，不迁移。
- 列表与详情只增加字段。`create_run` 的取模板、填运行时输入、发消息逻辑不变。
- 新接口放在新文件 `backend/app/api/routes/smartaccess_canvas.py`，前缀 `/api/smartaccess/canvas`，鉴权沿用 `require_smartaccess_auth`。

## 7. SpecLabOS 前端

### 7.1 SmartAccess 模板页（改造现有页）

- 列表增加「来源」列（云端创建 / 站端发布）与来源筛选；`stale` 为真的行标「待复核」。
- 顶部增加「新建工作流」，进入画板。
- 行操作按来源区分：

| 来源 | 操作 |
| --- | --- |
| 云端创建 | 编辑（进画板）、下发、删除 |
| 站端发布 | 查看（只读画板）、下发、另存为云端副本（进画板编辑）、删除 |

- 下发抽屉沿用现有实现。

### 7.2 画板页（新增）

独立全屏路由，隐藏侧边栏。路由拆成「登录校验」和「应用外壳」两层，画板只套登录校验。

- 路由：`/smartaccess-canvas/new`、`/smartaccess-canvas/edit/:templateId/:version`、`/smartaccess-canvas/view/:templateId/:version`，`source_device_id` 走查询参数。
- 布局：

| 区域 | 内容 |
| --- | --- |
| 顶栏 | 两层：深色标题条（返回、面包屑、版本徽章）+ 白色工具栏（标题、设备名、自动布局、适配画布、校验、取消、保存） |
| 左侧节点库 | 「鼠标键盘」单击 / 双击 / 快捷键 / 回车，「输入」输入，「识别」OCR，「等待」等待。分组带强调色，条目为图标块 + 名称 + 一行说明；点击或拖入画布添加（折叠暂未实现） |
| 中间画布 | 点阵背景、缩放控制、小地图（按分组着色、纯展示不可交互）、底部悬浮校验条 |
| 右侧 | 无属性面板 |

- 开始与结束节点在进入编辑时自动创建，不可删除。

### 7.3 新建的第一步：选设备

点「新建工作流」先弹选设备窗口，分两组：

- 「SmartAccess 接入」：来自 `GET /api/smartaccess/devices`，可选。未发布锚点配置的设备置灰并提示「未发布锚点配置，请在站端重新发布」。
- 「API 接入」：来自 `GET /api/devices` 中 `adapter_type` 不是 `smartaccess` 的设备，置灰并提示「后续支持」。

选定设备后进入画布。

### 7.4 节点

- 收起：头部两行——分组色图标块 + 标题（有锚点的动作显示锚点 ID，未选时显示动作名）+ 等宽字体的一行参数摘要，右上角执行序号徽标；悬停显示删除按钮。头部染分组浅色底。
- 展开：点击卡片头部展开成表单，再次点击收纳；同一时刻只展开一个节点，点画布空白也收起。

| 表单项 | 控件 | 说明 |
| --- | --- | --- |
| 视图 | 下拉 | 设备锚点配置里的视图 |
| 锚点 | 下拉 | 按所选视图过滤，显示锚点 ID；`wait` 节点没有这两项 |
| 输入值 | 输入框 | `type`：提示可用 `{input}`、`{date}` |
| 输入模式 | 单选 | `type`：自由输入 / 递增式 |
| 递增规则 | 「配置…」按钮 | `type` 且递增式：进二级弹窗，字段同站端（变量名、模板、日期格式、起始值、计数位数、最小值、最大值、循环） |
| 快捷键 | 输入框 | `hotkey` |
| 匹配方式、期望文本、超时、轮询 | 下拉、输入框、数字框、数字框 | `ocr` |
| 等待时长 | 数字框 | `wait` |
| 动作后等待 | 数字框 | 全部动作节点 |
| 执行前确认 | 开关 | 全部动作节点 |
| 删除 | 按钮 | — |

表单容器加 `nodrag`、`nowheel`，交互时不触发画布拖拽与缩放。

### 7.5 连线规则

每个动作节点左侧一个入端口、右侧一个出端口（白底圆环、描边取分组色，悬停有光晕提示）；`start` 只有出端口，`end` 只有入端口。连线为平滑贝塞尔曲线，带流动虚线与箭头。拒绝以下连线并给一句轻提示：自环、连入 `start`、从 `end` 连出、目标已有入边、来源已有出边。删除中间节点时自动把前驱连到后继。

自动布局按链路顺序从左到右等距排布，不引入额外的布局库。

### 7.6 校验

- 本地即时：必填项与链路完整性，直接标在节点上。
- 服务端：点「校验」与保存时调用校验接口，结果按节点 ID 映射回画布高亮；校验条列出问题，点击定位到节点。

### 7.7 保存

弹窗填写名称、模板 ID、版本、备注。新建时模板 ID 由名称生成（去除非法字符，空则回退 `workflow-` 加时间戳），可改。保存成功后停留在画板，顶栏版本徽章更新为已保存的版本与编号；再次保存生成下一个版本。

### 7.8 只读与另存

站端模板用展示用的「工作流 → 画布」转换铺成一行：表单只读，没有节点库，不能连线。点「另存为云端副本」进入编辑态，保存时按新模板处理。

工作流里出现画布无法表达的字段时，只读视图照常展示，但禁用「另存为云端副本」并提示原因，避免另存时悄悄丢字段。

### 7.9 工程结构

```text
frontend/src/pages/SmartAccessCanvasPage.jsx
frontend/src/components/smartaccessCanvas/
  canvasContext.js       画布内节点共用的操作与只读信息
  CanvasEditor.jsx       画布与连线规则
  StepNode.jsx           节点卡片
  StepNodeForm.jsx       按动作渲染的表单
  IncrementRuleDialog.jsx  递增规则
  NodePalette.jsx        左侧节点库
  DevicePicker.jsx       选设备
  SaveTemplateDialog.jsx 保存
  canvasModel.js         序列化、链路顺序、增删节点、工作流转画布
  nodeLibrary.js         动作元数据与默认值
frontend/src/services/smartaccessCanvasApi.js
frontend/src/styles/smartaccess-canvas.css
```

新增依赖只有 `@xyflow/react`。

## 8. SmartAccess 站端（摘要）

详见 SmartAccess 仓库的同名 spec。

- 设备接入页「发布」：载荷带上锚点配置与锚点版本（§5.1）。
- 远程任务消费：启动运行前依次检查消息是否过期、本机是否存在该锚点配置、工作流是否通过本机锚点校验；任一不过即回传 `run.rejected` 并带原因，不启动运行。
- 云端模板自动拉取：刷新模板索引时下载新增或有更新的云端模板，按本机锚点校验后存到 `workspace/templates_cloud/`。
- 模板页「运行」：对本地模板与拉取成功的云端模板可直接运行。

## 9. 错误处理

| 场景 | 行为 |
| --- | --- |
| 设备未发布锚点配置 | 选设备时置灰并提示；直接调保存接口时校验返回问题 |
| 编排后设备锚点被重新发布 | 列表标「待复核」；再次保存时按最新锚点重新校验 |
| 同版本已存在 | 未带 overwrite 时保存返回 409 与建议版本，前端提示另存新版本或选择覆盖当前版本 |
| 无设备 control 权限 | 保存、下发返回 403，与现有一致 |
| 执行端离线 | 消息在队列积压；超过排队超时后平台标为排队超时；站端之后收到该消息也不执行 |
| 站端校验闸拒绝 | 回传 `run.rejected`，`error_type` 为 `WorkflowNotMigratable`（工作流含无法迁移的旧步骤）、`AnchorProfileMissing`、`WorkflowAnchorMismatch` 或 `TaskExpired`，平台运行详情显示原因 |
| 画布保存失败 | 前端保留画布状态并提示，不丢失编辑内容 |
| 站端拉取时平台不可用 | 跳过本轮，不影响本地模板 |
| 拉取的模板契约不合法或锚点不匹配 | 保留记录，标「不可运行」并显示原因 |

## 10. 测试

### SpecLabOS 后端（pytest + mongomock）

`tests/test_smartaccess_canvas_service.py`（新增）：

- 单链判定：合法链路；缺少起止节点；分叉；孤立节点；环。
- 七种动作各自的转换结果；步骤编号；`wait` 不带锚点；非 `ocr` 不带匹配字段。
- 必填校验：锚点不存在、视图不存在、`type` 无值、`hotkey` 无值、`ocr` 缺期望文本、正则不可编译。
- 保存：写入 `source = web`、`layout`、`remark`、`anchors_revision`、`created_by`；同版本冲突返回 409 与 `next_version`。

`tests/test_smartaccess_routes.py`（扩展）：

- 设备同步带锚点入库；不带锚点的同步不覆盖已有锚点；设备列表与详情接口。
- 画布校验与保存接口；模板列表与详情带 `source`、`stale`。
- 云端模板经 `create_run` 生成的消息 `workflow` 与站端模板同形，且带 `expires_at`；运行记录带 `template_source`。

### SmartAccess（pytest）

见 SmartAccess 仓库 spec 的测试一节。

### 前端

手工走查：新建 → 选设备 → 拖节点 → 连线（含被拒绝的连线）→ 配置参数 → 校验 → 保存 → 列表显示来源 → 下发 → 站端执行 → 运行详情更新；只读画板；另存为云端副本；设备锚点更新后的「待复核」。

## 11. 交付顺序、分支与版本

交付顺序：

1. SpecLabOS：设备锚点存储与读接口。
2. SmartAccess：发布带锚点。
3. SpecLabOS：画布服务与接口。
4. SpecLabOS：模板页改造与画板。
5. SmartAccess：消费校验闸与过期任务。
6. SmartAccess：云端模板自动拉取与「运行」。
7. 本机联调（SmartAccess 桌面端 + 本机 SpecLabOS + RabbitMQ，飞书站端）。

分支：两个仓库各建 `feature/workflow-orchestration`。功能分支上不改版本号，合入 `develop` 时再按语义化版本升次版本号；CHANGELOG 先写「未发布」条目，SmartAccess 的 README 补充发布与云端模板的说明。

## 12. 不在本次范围

- API 标准接入设备的画布编排（本期只在选设备时区分并置灰）。
- 条件分支与并行执行。
- 风险级规则（`develop` 上没有该概念）。
- 在平台上编辑站端发布的模板（只能另存为云端副本后编辑）。

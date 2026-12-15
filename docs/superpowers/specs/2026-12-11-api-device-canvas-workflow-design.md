# API 接入设备的画布编排与标准接入：设计

> 日期：2026-12-11
> 分支：基于 `develop` 新建 `feature/device-canvas-workflow`
> 关联文档：`2026-12-07-smartaccess-canvas-workflow-design.md`、`docs/device-access-api-standard.md`（SLS-PR-01）、SmartLabStandards 的 SLS-TL-01

## 1. 目标

把"本地编排"从表单式、即编即跑，换成与 SmartAccess 一致的画布编排：选一台 API 接入设备，把它的能力拖成一条线、配好参数，保存为带版本的工作流模板，再从模板下发运行。

本次要做到四件事：

1. **历史设备照常可用**：NMR、GPC、Raman 等现有设备在新画布里直接能编排、能下发。
2. **新设备只加配置**：按 SLS-PR-01 实现接口的设备，在平台加一份配置就能出现在画布里，不写设备模块。
3. **页面结构统一**：工作流中心是统一的模板列表，任务中心是统一的任务列表，运行详情两边结构一致。
4. **给多设备联动留口子**：画布节点从第一版就带设备标识。

多设备顺序下发、AGV 节点、跨设备参数传递不在本次范围。

## 2. 已确定的决策

| 议题 | 决定 |
| --- | --- |
| 实现路线 | 抽出通用画布内核，两种画布各自注册节点；后端新增与 SmartAccess 同构的工作流模板模块，统一列表由后端拼接 |
| 画布范围 | 一次编排一台设备 |
| 保存方式 | 版本化模板：默认保存为新版本，旧版本保留；编辑已有版本时可选择覆盖当前版本（2026-12-15 补充）；下发时基于模板创建运行 |
| 历史设备 | 现有设备模块不动，在画布里照常可用 |
| 新设备 | 按 SLS-PR-01 以配置接入，由通用适配器执行，不写设备模块 |
| 执行前确认 | 本次不做。平台现在并不拦截，画布节点上不放这个开关 |
| 运行时输入 | 沿用 SmartAccess 的 `{input}` 占位符，下发时填写 |
| 参数引用 | 沿用 SLS-TL-01 的 `${step-1.task_id}` |
| 任务中心 | 两类任务合并为一个列表；API 任务也有事件摘要和数据结果 |
| 前端技术 | 继续用 React Flow 和 JSX，不新增 npm 依赖，不引入 TypeScript |
| 测试 | 完整流程和验收由项目负责人自己做，开发侧不跑完整流程；后端核心链路保留自动化测试，不依赖真实设备 |

## 3. 名词

- **历史接口设备**：现有 `backend/app/devices/` 下注册的设备，调用厂商私有接口。
- **标准接口设备**：按 SLS-PR-01 暴露 HTTP 接口、在平台以 `adapter_type: standard_api` 配置接入的设备。
- **设备能力目录**：一台设备可供画布使用的动作清单，含能力键、名称、参数定义；标准接口设备还含任务类型清单和支持的标准动作。
- **能力目录版本**：设备能力目录规范化后的 SHA-256，用于判断模板是否"待复核"。
- **工作流模板**：画布保存的产物，由"模板 ID + 版本"唯一确定。内容是一份线性步骤序列（SLS-TL-01 第 2 章的形状）加画布布局。
- **节点**：画布上的一张卡片。API 设备画布有能力节点和等待节点两种动作节点。

## 4. 总体结构与数据流

```mermaid
flowchart LR
  subgraph 前端
    T[工作流模板列表] -->|新建| P[选设备]
    P -->|SmartAccess 接入| SC[SmartAccess 画布]
    P -->|API 接入| DC[API 设备画布]
    SC --> S[(smartaccess_templates)]
    DC --> W[(workflow_templates)]
    T -->|下发| R[任务运行列表]
    R --> D[运行详情]
  end
  subgraph 后端
    CS[画布服务：校验与转换]
    CAT[设备能力目录]
    SA[标准接入适配器]
    ENG[工作流引擎]
  end
  DC --> CS --> W
  CAT --> DC
  W -->|基于模板创建运行| ENG
  ENG --> SA --> DEV[标准接口设备]
  ENG --> LA[LocalAdapter] --> HDEV[历史接口设备]
```

```text
① 新建   模板页「新建工作流」→ 选设备 → 按接入方式进入对应的画布
② 编排   浏览器读设备能力目录生成节点库 → 拖节点、连线、配参数 → 本地即时校验
③ 保存   POST workflow-canvas/validate（即时反馈）→ POST workflow-canvas/save（校验 + 转换 + 存为新版本）
④ 下发   模板行「下发」→ 填运行时输入 → POST workflow-runs（解析 {input}，创建运行）→ 引擎逐步执行
⑤ 查看   任务运行列表（两类合并）→ 运行详情（基础信息、步骤、事件、数据结果）
```

## 5. 前端

### 5.1 页面与路由

| 路由 | 页面 | 说明 |
| --- | --- | --- |
| `/workflows/templates` | 工作流模板 | 新增，统一列表 |
| `/device-canvas/:templateId/:version?/:mode?` | API 设备画布 | 新增，全屏，隐藏侧边栏；`templateId` 为 `new` 表示新建，可用 `?device_key=` 预选设备 |
| `/smartaccess-canvas/:templateId/:version?/:mode?` | SmartAccess 画布 | 路由不变，改用内核；支持 `?device_id=` 预选设备 |
| `/tasks/runs` | 任务运行 | 新增，统一列表 |
| `/tasks/external-experiment-dispatches` | 外部实验任务 | 不变 |
| `/runs/:runId` | 运行详情 | 统一后的详情页 |

- **重定向**，保证旧书签不失效：`/workflows`、`/workflows/local-builder`、`/workflows/smartaccess-templates` 指向 `/workflows/templates`；`/tasks`、`/tasks/device-runs`、`/tasks/orchestration-runs`、`/tasks/smartaccess-runs` 指向 `/tasks/runs`；`/smartaccess/runs/:runId` 指向 `/runs/:runId`。
- **侧边栏**：「工作流中心」变成单个链接，指向模板列表；「任务中心」下是「任务运行」和「外部实验任务」。顶栏两处提到"本地编排""编排任务"的说明文字同步修改。
- **移除**：「本地编排」页和即编即跑入口，以及 `WorkflowCenterPage`、`WorkflowBuilderPage`、`WorkflowStepForm`、`WorkflowStepList`、`SmartAccessTemplatesPage`、`SmartAccessRunsPage`。`TaskCenterPage` 改为「任务运行」「外部实验任务」两个页签。

### 5.2 工作流模板列表

- 列：模板 ID、版本、名称、接入方式、来源、目标设备、步骤数、发布人、发布时间、操作。
- 筛选：关键字、接入方式（API 接入、SmartAccess 接入）、来源（云端创建、站端发布）。
- 「待复核」标记：API 模板的能力目录变了、SmartAccess 模板的锚点配置变了，都会标出来。
- 操作：

| 接入方式与来源 | 操作 |
| --- | --- |
| API 接入 | 编辑（进画布）、下发、删除 |
| SmartAccess，云端创建 | 编辑、下发、删除 |
| SmartAccess，站端发布 | 查看、另存为云端副本、下发、删除 |

- 「新建工作流」先弹选设备窗口，两组都能选：API 接入、SmartAccess 接入。没有控制权限的设备置灰；SmartAccess 设备未发布锚点配置的置灰。选定后进入对应的画布。
- 目标设备一列显示设备名称，悬停看设备标识。

### 5.3 任务运行与运行详情

任务运行列表：

- 列：任务编号、工作流名称、接入方式、目标设备、执行端、状态、进度、模板、启动时间。执行端只有 SmartAccess 任务有值。
- 筛选：关键字、状态、接入方式。

运行详情，两种来源共用一页，都是四块：

| 区块 | 内容 |
| --- | --- |
| 基础信息 | 运行编号、工作流名称、接入方式、模板、目标设备、状态、进度、触发方式、操作人、开始与结束时间。锚点配置、SmartAccess 执行端只在 SmartAccess 任务里出现 |
| 步骤时间线 | 每一步的状态、时间，可查看输入参数和响应结果 |
| 事件摘要 | 事件列表，可查看事件数据 |
| 数据结果 | 已绑定的文件和建议关联的文件，可绑定、取消关联 |

### 5.4 画布内核

内核是两种画布共用的部分，从现有 SmartAccess 画布里抽出来：

```text
frontend/src/
  components/canvasKit/              通用画布内核
    CanvasShell.jsx                  页面外壳：标题条、工具栏、底部校验条、主体布局
    CanvasEditor.jsx                 React Flow 封装：拖入、删除后接回、自动布局、小地图、定位节点
    NodePalette.jsx                  节点库，按注册表分组渲染
    CanvasNode.jsx                   通用节点卡片，表单由注册表提供
    SaveTemplateDialog.jsx           保存弹窗
    DevicePicker.jsx                 选设备窗口，两种接入方式都能选
    graphRules.js                    单链规则：连线、删除接回、自动布局、序列化
    canvasContext.js
    icons.jsx
    canvas-kit.css
  components/smartaccessCanvas/      SmartAccess 专用：节点注册、锚点表单、截图预览、递增规则
  components/deviceCanvas/           API 设备画布专用：节点注册、按参数定义渲染的表单、引用选择、Raman 专用表单
```

每种画布向内核登记自己的节点，一个登记项包含：

| 字段 | 说明 |
| --- | --- |
| `type` | 节点类型 |
| `label`、`group`、`color`、`icon` | 节点库里显示的名称、分组、强调色、图标 |
| `kind` | 起止节点或动作节点 |
| `createDefaultData` | 新节点的默认数据 |
| `summarize` | 卡片上的一行参数摘要 |
| `validate` | 本地即时校验 |
| `FormComponent` | 点击卡片展开的参数表单 |

图规则这次只有单链一种，通过参数传给编辑器，多设备联动时再增加有向无环图的规则。SmartAccess 画布登记它现有的七种动作节点，外观和行为不变。

### 5.5 API 设备画布的节点库

和 SmartAccess 画布一样，进画布前先选一台设备，节点库按这台设备的能力目录生成。

| 设备类型 | 节点库 |
| --- | --- |
| 历史接口设备 | 一组「设备能力」，列出这台设备的全部可用动作 |
| 标准接口设备 | 三组。**任务**：设备声明的每个任务类型一个节点，如"碳谱检测"。**控制**：启动、暂停、继续、停止任务，设备声明支持哪些就显示哪些。**查询**：查询任务状态、获取任务结果、查询设备状态 |

- 两种设备都另有一个「等待」节点。
- 标准接口设备的能力目录取不到时（设备离线且没有缓存），按 L0 显示基本节点，任务参数改为手填 JSON，节点库顶部给出提示。

### 5.6 节点卡片与表单

- 卡片样式与 SmartAccess 画布一致：强调色图标、标题、一行参数摘要、右上角步骤编号。点击卡片展开表单。
- **步骤编号就是步骤 ID**，如 `step-3`，创建时分配、固定不变，插入节点不会重排。
- **历史能力节点**：按能力的参数定义生成表单，另有一个"步骤说明"。表单写法沿用现在的做法：数字框、开关、文本框、JSON 文本框。
- **任务节点**：任务类型由节点决定。表单分两块：
  - 任务参数：按该任务类型的参数定义生成，支持嵌套。另有"创建后立即启动"（默认开）、设备端方法、备注。
  - 等待策略："等到任务完成再继续"（默认开）、轮询间隔（默认 5 秒）、最长等待（默认 3600 秒）、"超时后停止设备上的任务"（默认开）。
- **控制节点与查询节点**：只有"任务 ID"一项，可以直接填，也可以用引用。
- **等待节点**：等待时长，大于 0 且不超过 86400 秒。
- **按参数定义渲染**支持这几类：字符串（有枚举时用下拉）、数字、布尔、基本类型数组、对象（最多嵌套三层）。其余类型用 JSON 文本框。必填项标红，字段说明做成悬停提示，定义里的默认值作为初始值。
- **参数引用**：数字和字符串输入框旁有"引用"按钮，列出链上靠前的步骤。前一步是任务节点时插入 `${step-N.task_id}`，否则插入 `${step-N.}`，由用户补上字段名。
- **运行时输入**：参数值里写 `{input}` 的，下发时弹窗填写。
- **Raman 专用表单**：采集节点的"表单与 JSON 切换"、默认采集参数、回调地址，以及编排时试对焦的"镜头对焦"按钮，全部保留，做成该能力的专用表单。

### 5.7 校验、保存与待复核

- 本地即时校验：链路完整性、必填项、数值范围、引用的步骤是否靠前。
- 点「校验」和保存时调服务端校验，问题按节点标红，底部校验条可点击定位。规则见 7.2。
- 保存弹窗与 SmartAccess 相同：名称、模板 ID、版本、备注。默认保存为新版本，旧版本保留；编辑已有版本后保存，模板 ID 不变，版本号自动递增，也可切换为覆盖当前版本（2026-12-15 补充，覆盖保留首次发布人与时间，历史运行保留步骤快照）。
- 待复核：保存时记下设备能力目录的版本。列表里比较模板记录的版本与设备当前版本，不一致就标"待复核"。

## 6. 画布格式与转换

### 6.1 画布 JSON

格式标识为 `device-canvas/v1`，结构与 `sa-canvas/v1` 相同（节点、连线、坐标）。

```json
{
  "format": "device-canvas/v1",
  "device_key": "nmr_2278",
  "nodes": [
    { "id": "start", "type": "start", "position": { "x": 0, "y": 200 } },
    { "id": "step-1", "type": "capability", "position": { "x": 340, "y": 200 },
      "data": {
        "deviceKey": "nmr_2278",
        "actionKey": "nmr.upload_task_info",
        "displayName": "下发检测参数",
        "params": { "task_info": [{ "sample_id": "S-001" }] },
        "description": "按本次实验方案填写参数"
      } },
    { "id": "step-2", "type": "wait", "position": { "x": 680, "y": 200 }, "data": { "waitSeconds": 10 } },
    { "id": "end", "type": "end", "position": { "x": 1020, "y": 200 } }
  ],
  "edges": [
    { "id": "e1", "source": "start", "target": "step-1" },
    { "id": "e2", "source": "step-1", "target": "step-2" },
    { "id": "e3", "source": "step-2", "target": "end" }
  ]
}
```

### 6.2 节点数据

| 字段 | 适用节点 | 说明 |
| --- | --- | --- |
| `deviceKey` | 能力节点 | 执行该步的设备，本次恒等于画布设备 |
| `actionKey` | 能力节点 | 能力键。任务节点是其标准设备的 `{vendor}.task_create` |
| `displayName` | 能力节点 | 步骤显示名，默认取能力名或任务类型名 |
| `params` | 能力节点 | 参数，见 6.3 |
| `description` | 能力节点 | 步骤说明，可选 |
| `waitSeconds` | 等待节点 | 等待时长 |

### 6.3 画布到步骤

| 画布 | 步骤 |
| --- | --- |
| 节点 ID | `step_id` |
| `deviceKey` | `device_key` |
| `actionKey` | `action_key` |
| `displayName` | `display_name` |
| `params` | `params`。能力节点的 `description` 同时写入 `params.description`，沿用运行详情现在读取说明的位置 |
| — | `confirm_params` 恒为 `{}` |
| 等待节点 | `action_key` 为 `system.wait`，`params` 为 `{"wait_seconds": N}` |

步骤按链路顺序排列，起止节点不生成步骤。模板的 `workflow` 字段就是 SLS-TL-01 第 2 章的形状：`name`、`device_key`、`description`、`created_by`、`source`（取 `template`）、`steps`。

任务节点的 `params`：

| 字段 | 默认值 | 说明 |
| --- | --- | --- |
| `task_type` | — | 任务类型，必填，须在设备的任务类型清单里 |
| `params` | `{}` | 任务参数，须符合该任务类型的参数定义 |
| `auto_start` | `true` | 创建后立即启动 |
| `method_id` | 空 | 设备端方法模板 |
| `remark` | 空 | 备注 |
| `wait_until_done` | `true` | 等到任务终态再继续 |
| `poll_interval_seconds` | `5` | 轮询间隔，不小于 1 |
| `timeout_seconds` | `3600` | 最长等待，不超过 604800 |
| `stop_on_timeout` | `true` | 等待超时或放弃时是否停止设备上的任务 |

### 6.4 参数引用与运行时输入

- **参数引用**写法是 `${步骤ID.字段路径}`，如 `${step-1.task_id}`。整串就是一个引用时，结果沿用原来的类型；引用嵌在更长的文本里时按文本拼接。运行到该步骤时解析，只认前面已完成步骤的结果，解析不了时该步骤失败并写明原因。
- **运行时输入**写在字符串参数值里，占位符是 `{input}`。下发时按弹窗填写的值做文本替换。`runtime_inputs` 的键是 `<步骤ID>.<参数路径>`，如 `step-1.params.sample_name`。

## 7. 后端

### 7.1 模板记录

新集合 `workflow_templates`，字段与 `smartaccess_templates` 对应：

| 字段 | 说明 |
| --- | --- |
| `template_id`、`template_version` | 标识，两者组合唯一 |
| `name`、`description`、`remark` | 名称、说明、备注 |
| `device_key` | 目标设备 |
| `access_type` | 固定为 `api` |
| `source` | 固定为 `web` |
| `status` | 固定为 `published` |
| `workflow` | SLS-TL-01 形状的工作流，含 `steps` |
| `layout` | 画布 JSON |
| `step_count` | 步骤数 |
| `catalog_revision` | 保存时的设备能力目录版本 |
| `published_by`、`published_at`、`updated_at` | 发布人与时间 |

版本规则与 SmartAccess 云端模板一致：同一"模板 ID + 版本"已存在时保存失败，返回 409 和建议版本。

### 7.2 画布服务

新增 `WorkflowCanvasService`，提供校验和保存两个方法。单链判定与 SmartAccess 画布共用同一段代码，挪到公共模块。

校验规则：

1. **结构**：恰好一个开始、一个结束，从开始到结束是一条线，无环、无孤立节点，至少一个动作节点。
2. **动作**：能力节点的 `actionKey` 必须在设备能力目录里，`deviceKey` 必须等于画布设备。
3. **历史设备节点**：参数定义里的必填项不能为空。只查必填，不按类型严查，保证现有用法不受影响。
4. **任务节点**：`task_type` 在设备的任务类型清单里；任务参数（`params` 里的 `params`）按该任务类型的参数定义做完整校验。
5. **引用**：`${…}` 里的步骤 ID 必须是链上靠前的步骤。
6. **数值范围**：等待时长、轮询间隔、最长等待在 6.3 规定的范围内。
7. **标识**：模板 ID、版本的字符规则与 SmartAccess 相同，保留字 `new` 不可用；画布 JSON 的 `device_key` 与请求里的一致。

### 7.3 设备能力目录

新增设备能力目录的构造方法，输入设备标识，输出：

```text
{ device_key, name, standard, revision,
  actions: [{ action_key, name, description, step_mode, parameter_schema }],
  task_types: [{ task_type, name, params_schema }],
  supported_actions: ["task.create", …] }
```

- `parameter_schema` 是能力的原始 JSON Schema。
- `task_types` 和 `supported_actions` 只有标准接口设备才有。
- 历史接口设备的内容来自代码里注册的能力声明，不含标记为隐藏的动作。
- 标准接口设备的内容来自 `GET /device/info`，结果缓存 5 分钟；取不到时沿用上一次成功的结果。
- `revision` 是目录内容规范化 JSON 的 SHA-256。

### 7.4 标准接入的配置

在 `backend/app/device_integrations/<设备目录>/` 下放一份 `device.yaml`，不需要 `capabilities.py`：

```yaml
device_type: DemoSpectrometer
category: 光谱仪
adapter_type: standard_api
vendor: demo

instances:
  通用-演示实验室-示例光谱仪-01:
    name: 示例光谱仪-01
    endpoints:
      base_url: http://<device-host>/api/v1
      auth_token_env: DEMO_SPECTROMETER_TOKEN   # 存放 Token 的环境变量名
```

- 平台启动时为每个标准接口设备登记一组标准能力，能力键是 `{vendor}.task_create` 这样，对应关系按 SLS-PR-01 附录 7.1。
- 设备的真实地址可以放在不入库的 `config/devices.yaml` 里，优先级高于 `device.yaml`。
- Token 只从环境变量读，不进仓库。默认用 `Authorization: Bearer`，设备要求 API Key 时在实例里配 `auth_type: api_key`，改用 `X-API-Key`。
- 单次调用的超时取实例的 `timeout_seconds`，没配时 30 秒。

### 7.5 标准接入适配器

新增 `StandardApiAdapter`，登记为 `standard_api`。`adapter_type` 是它的设备都走这里，其余设备仍走 `LocalAdapter`。

| 能力键 | 名称 | 参数 |
| --- | --- | --- |
| `{vendor}.task_create` | 下发任务 | 见 6.3 |
| `{vendor}.task_start`、`task_pause`、`task_resume`、`task_stop` | 启动、暂停、继续、停止任务 | `task_id` |
| `{vendor}.task_status` | 查询任务状态 | `task_id` |
| `{vendor}.task_results` | 获取任务结果 | `task_id` |
| `{vendor}.task_files` | 获取任务文件 | `task_id` |
| `{vendor}.device_status` | 查询设备状态 | 无 |

"下发任务"的执行过程：

1. 调 `POST /tasks`，幂等键用"运行 ID 加步骤 ID"。
2. 开启等待时轮询 `GET /tasks/{id}`，直到任务进入终态。
3. 任务完成后一并取回结果，作为这一步的结果返回。
4. 任务失败或被取消时这一步失败，错误信息取设备返回的内容。
5. 等待超时时这一步失败，按节点配置决定是否调停止接口。

状态映射：

| 设备侧 | 平台侧 |
| --- | --- |
| 任务 `COMPLETED` | 步骤成功 |
| 任务 `FAILED`、`CANCELED` | 步骤失败 |
| 任务 `CREATED`、`QUEUED`、`RUNNING`、`PAUSED` | 继续等待 |
| 设备 `IDLE`、`BUSY`、`MAINTENANCE`、`ERROR` | 设备监控里的空闲、运行中、维护、错误 |

设备监控对标准接口设备改为读 `GET /device/status`。

### 7.6 引擎改动

1. **参数引用解析**：调度器记下每个已完成步骤的结果，执行下一步之前解析 `params` 里的 `${…}`。
2. **内置等待**：`action_key` 为 `system.wait` 时由运行器直接等待，不走适配器，不占设备锁。
3. **启动清理**：服务启动时，把上一次遗留的"运行中"运行标为失败，原因为"服务重启，运行被中断"，其中仍在运行的步骤一并标为失败。"排队中"的运行照常重新调度。服务是单进程部署，不会误伤别的实例正在执行的任务。
4. **运行记录**：`workflow_runs` 增加 `template_id`、`template_version`；基于模板创建的运行，`trigger_source` 为 `template`。

### 7.7 接口

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| POST | `/api/workflow-canvas/validate` | 校验画布，不落库 |
| POST | `/api/workflow-canvas/save` | 校验并保存为新版本；`overwrite=true` 时同版本已存在则原地覆盖（2026-12-15 补充） |
| GET | `/api/workflow-templates` | 统一模板列表，API 与 SmartAccess 拼在一起；筛选关键字、接入方式、来源 |
| GET | `/api/workflow-templates/{id}/versions/{version}` | API 模板详情，含画布和步骤 |
| DELETE | `/api/workflow-templates/{id}/versions/{version}` | 删除 API 模板版本 |
| POST | `/api/workflow-runs` | 基于模板创建运行，带上运行时输入 |
| GET | `/api/workflow-runs/{run_id}` | 已有接口，补充 API 运行的模板信息、事件和数据结果 |
| POST | `/api/workflow-runs/{run_id}/data-bindings` | 把数据文件绑定到运行 |
| DELETE | `/api/workflow-runs/{run_id}/data-bindings/{file_id}` | 取消绑定 |
| GET | `/api/devices/{device_key}/catalog` | 设备能力目录 |

- 模板列表每条带 `access_type`（`api` 或 `smartaccess`）和 `source`。公共字段是模板 ID、版本、名称、目标设备、步骤数、状态、是否待复核、备注、发布人、发布时间；SmartAccess 的条目另带执行端。
- 权限：查看类接口登录即可；保存、删除、下发需要该设备的控制权限，管理员不受限；数据绑定沿用现有接口的鉴权方式。
- 即编即跑的 `POST /api/workflows` 保留不动。

### 7.8 运行详情与数据结果

- **事件**：API 运行的事件取自平台已经在写的运行事件记录，整理成与 SmartAccess 事件相同的字段。
- **数据结果**：建议关联按"设备加任务时间窗"计算，API 运行用目标设备，时间窗从任务开始到结束再加 10 分钟宽限，和 SmartAccess 的规则一致。
- SmartAccess 自己的绑定接口保留。

## 8. 模拟标准设备

新增 `backend/mock_devices/standard_device.py`，一个实现 SLS-PR-01 接口的 FastAPI 小服务，不随主服务启动。

- 接口：设备信息、设备状态、下发任务、任务详情、任务控制、任务结果、任务文件。
- 任务创建后模拟运行若干秒完成，时长可由任务参数指定，也可以指定模拟失败。
- 内置两个任务类型：标准采集、清洗。
- 用途：开发自测、后端端到端测试、以后给设备厂商当参考实现。

## 9. 错误处理

| 场景 | 处理 |
| --- | --- |
| 画布结构不是一条线 | 校验指出节点，不落库 |
| 动作已不在设备能力目录里 | 校验指出节点和动作 |
| 必填参数缺失、任务参数不符合定义 | 校验指出节点和参数 |
| 引用了靠后或不存在的步骤 | 校验指出节点 |
| 模板版本已存在 | 409，带上建议版本 |
| 标识不合法 | 400 |
| 下发时模板不存在 | 404 |
| 运行时输入缺失 | 400，列出缺的参数，不创建运行 |
| 运行时引用解析不了 | 该步骤失败，写明引用的内容 |
| 标准设备任务失败或被取消 | 该步骤失败，错误信息取设备返回的内容 |
| 等待超时 | 该步骤失败，按节点配置决定是否停止设备任务 |
| 标准设备业务错误 | 按业务码转成中文：设备忙、不支持该能力、状态冲突、硬件或工艺异常等 |
| 标准设备网络异常 | 连接失败或响应超时，该步骤失败，设备状态记为离线 |
| 服务重启 | 遗留的运行标为失败并注明原因 |

## 10. 兼容性

- SmartAccess 画布改用内核后，路由、保存、下发、站端发布与拉取的行为都不变。
- 现有运行记录不受影响，模板信息为空的旧运行照常显示。
- `POST /api/workflows` 和设备动作接口保留。
- 历史接口设备的执行逻辑不改，校验只查必填项。

## 11. 测试与验收分工

完整流程和验收由项目负责人自己做：开发环境走不了完整流程，真实设备也连不上，开发侧不做端到端验证，也不做前端走查。

开发侧只保留后端核心链路的自动化测试，它们不依赖真实设备：

| 文件 | 覆盖 |
| --- | --- |
| `tests/test_workflow_canvas_service.py` | 单链判定与转换；各项校验规则；运行时输入键的提取；标识规则；能力目录版本 |
| `tests/test_step_params.py` | 参数引用与运行时输入：整串引用保留类型、嵌在文本里、引用不存在、占位符替换与缺失 |
| `tests/test_standard_api_adapter.py` | 下发并等待成功、失败、取消、超时并停止；业务码与网络错误分类；认证头与幂等键 |
| `tests/test_workflow_template_routes.py` | 校验、保存、版本冲突、统一列表、详情、删除、基于模板创建运行、缺运行时输入 |
| `tests/test_workflow_run_detail.py` | API 运行的详情含事件与建议关联；绑定与解绑 |
| `tests/test_device_catalog.py` | 历史设备与标准接口设备的目录构造及版本计算 |

SmartAccess 画布现有的单链测试改为引用公共模块，保持通过。

开发侧每完成一个阶段只做两项检查：后端自动化测试通过，前端构建通过。

## 12. 交付顺序、分支与版本

交付顺序：

1. 后端地基：共用的单链规则、模板集合与画布服务、接口、引擎的几处改动。
2. 画布内核：从 SmartAccess 画布抽出，SmartAccess 画布回归不变。
3. API 设备画布：节点库、表单、校验、保存。
4. 标准接入：适配器、能力目录、模拟设备。
5. 页面统一：模板列表、任务列表、运行详情；移除旧页面并配置重定向。
6. 文档与版本。

分支：`feature/device-canvas-workflow`，从 `develop` 切出。功能分支上不改版本号，合入 `develop` 时按语义化版本升次版本号（1.7.0 → 1.8.0），侧边栏的版本文字一并同步（现在显示 v1.5.0，与 `package.json` 不一致）。README 里「画布编排」「当前接口状态」两节同步更新。

## 13. 不在本次范围

- 多设备顺序下发、AGV 节点、跨设备参数传递。
- 执行前确认闸门。另记一处已知出入：SLS-TL-01 写的是 `step_mode: manual`，代码里用的是 `confirm`，两边目前都不拦截，做确认闸门时一并统一。
- 条件分支与并行。
- 把历史设备迁移到标准接入。
- 设备与能力的在线管理界面。
- SLS-PR-01 的事件回调（L2），适配器只用轮询。
- 修订 SmartLabStandards：画布格式先记在本设计文档，稳定后再补进 SLS-TL-01。

## 14. 验收标准

以下由项目负责人在能连真实设备的环境里验收。

1. **历史设备**：选一台现有设备，在画布上拖三个动作配好参数，保存成模板；再次保存得到新版本，旧版本仍在；下发后在任务运行里看到这次运行和每一步的参数与响应。
2. **标准设备**：启动模拟标准设备，加一份配置，不写 Python；重启后它出现在选设备窗口，节点库里有任务、控制、查询三组；画一个"标准采集"任务节点，下发后等到完成，任务结果出现在运行详情里。
3. **引用与运行时输入**：先"下发任务"、再"查询任务状态"并用引用取得任务 ID，流程跑通；含 `{input}` 的参数在下发时弹窗填写，漏填时后端拒绝创建运行。
4. **校验**：设备能力目录变化后模板标"待复核"；引用靠后的步骤、任务类型不存在、必填项缺失，保存时被拦下并定位到节点。
5. **页面统一**：模板列表和任务列表里两种接入方式并排出现且可筛选；API 任务的运行详情有事件摘要和数据结果；旧地址重定向到新页面。
6. **回归**：SmartAccess 画布、模板下发、站端发布与拉取行为不变；现有后端测试通过。
7. **可靠性**：运行中途重启服务，该运行被标为失败并注明原因，不再永远停在运行中。

界面走查要点：

1. 新建 → 选设备 → 两种画布都能进入。
2. 历史设备画布：拖节点、连线被拒绝的提示、配参数、校验、保存、再保存出新版本、下发、运行详情。
3. 标准设备画布：三组节点库、任务节点表单、等待策略。
4. 参数引用按钮、运行时输入弹窗。
5. 模板列表、任务列表的筛选与操作；旧地址重定向。
6. SmartAccess 画布回归。

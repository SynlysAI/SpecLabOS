# 多工站设备 + AGV 联动调度：前端原型框架设计

> 状态：前端原型已完成（分支 `feature/multi-station-orchestration`）。AGV 与各工站的真实调度接口尚未提供，本阶段只做编排框架与交互原型，不对接真实运行。

## 1. 目标与范围

- 在「工作流中心」下新增「多工站调度」入口，用**父图**编排多个设备工站、AGV 转运、等待与人工确认。
- 设备工站是一个**子图**：右键 / 双击 / 卡片按钮进入，复用现有单设备工作流画板编排该工站内部流程。
- 原型阶段数据存在浏览器 `localStorage`；设备列表、设备能力目录、单设备模板均调用现有真实后端接口。
- 提供「模拟演练」：按父图顺序高亮节点并输出演练日志，不调用任何设备或 AGV 接口。

不在本阶段范围：后端多工站模板持久化、真实调度执行、AGV 厂商适配。

## 2. 入口与页面

| 位置 | 说明 |
| --- | --- |
| 侧边栏「工作流中心」 | 二级菜单：单设备工作流、多工站调度 |
| `/multi-station` | 多工站流程列表：新建、编辑、查看、删除、载入演示模板 |
| `/multi-station-canvas/:templateId/:version?/:mode?` | 全屏画板；父图与子图在同一页面内切换，面包屑显示层级 |

## 3. 父图

- 拓扑：**单链顺序编排**（一进一出），复用画布内核 `canvasKit/graphRules` 的连线、校验、自动布局规则。
- 节点类型：

| 类型 | 作用 | 关键数据字段 |
| --- | --- | --- |
| `station` | 设备工站，进入子图编排内部流程 | `deviceKey`、`deviceKind`（api / smartaccess）、`displayName`、`subflowMode`、`timeoutSeconds`、`onTimeout` |
| `agv` | 在工站与仓库之间转运样品、物料或载具 | `agvAction`（deliver / pickup / dropoff / return_home）、`sourceStationId`、`targetStationId`、`owner`（source_station / target_station / shared）、`sampleId`、`carrierId`、`timeoutSeconds`、`onTimeout`、`vendorParams` |
| `warehouse` | 仓库：AGV 来这里取物料，或把物料送到这里 | `displayName`、`description` |
| `wait` | 固定等待 | `waitSeconds` |
| `confirm` | 人工确认或交接后继续 | `title`、`description`、`timeoutSeconds`、`onTimeout`、`autoContinue` |

- AGV 的起点与终点：默认自动取链上相邻的设备工站或仓库（`上一步 → 下一步`），也可手动指定；手动指定的节点必须是设备工站或仓库。
- 仓库节点只作为转运的起点或终点：放在 AGV 转运节点前面表示小车来仓库取物料，放在后面表示小车把物料送到仓库。仓库不自带小车，AGV 归属要选公共 AGV 或另一侧工站自带。仓库的出入库接口后续对接，对接前含仓库的转运不能真实下发，只能模拟演练。
- `vendorParams` 为 JSON 扩展参数：AGV 厂商接口未定，先预留透传位，对接时按厂商文档填写。
- 校验（浏览器即时）：链路完整性、工站是否选了设备且设备仍存在、AGV 起终点合法性、等待时长、确认事项；子图问题会汇总到对应工站卡片上。

## 4. 子图

每个设备工站节点对应一条子图记录，保存在模板的 `subgraphs[节点ID]` 里：

```json
{
  "deviceKind": "api",
  "deviceKey": "nmr_2278",
  "templateId": "nmr_daily_check",
  "templateVersion": "1.0.0",
  "graph": { "format": "device-canvas/v1", "nodes": [], "edges": [] }
}
```

- **API 设备**：子图就是一张单设备画布（`device-canvas/v1`），能力目录、参数表单、引用前序步骤等全部复用现有实现。
- **SmartAccess 设备**：子流程引用站端已发布的模板，父图里只读查看步骤清单，可更换引用。
- **导入**：可把该设备已保存的单设备模板导入为该工站的独立子图副本，导入后可继续微调，与原模板互不影响。

## 5. 模板数据结构

```json
{
  "template_id": "multi-station-demo",
  "template_version": "1.0.0",
  "name": "多工站联调演示",
  "remark": "",
  "graph": {
    "format": "multi-station-canvas/v1",
    "nodes": [{ "id": "step-1", "type": "station", "position": { "x": 340, "y": 200 }, "data": {} }],
    "edges": [{ "id": "e-start-step-1", "source": "start", "target": "step-1" }]
  },
  "subgraphs": { "step-1": {} },
  "updated_at": "2026-12-13T12:00:00.000Z"
}
```

## 6. 模拟演练

按父图执行顺序逐个节点推进：工站执行 2 秒、AGV 转运 2.5 秒、等待最多演示 3 秒、人工确认停在节点上等待点「确认继续」。节点卡片按运行中 / 等待中 / 已完成高亮，右下角浮层输出日志；工站未配置子流程时给出提示并跳过设备执行。

## 7. 对接真实接口时的改造点

| 现在（原型） | 对接真实调度时 |
| --- | --- |
| 模板存 `localStorage`（`services/multiStationStore.js`） | 换成后端多工站模板接口，增删改查与版本管理沿用单设备模板的做法 |
| 模拟演练 | 后端新增父图运行器：按父图顺序执行，进入工站时下发该工站子图（等价于一次单设备工作流运行），并建立父子运行关联 |
| AGV 节点可以单独「真实下发这一步」 | 父图运行器走到 AGV 节点时调 `POST /api/agv/transports`，带上 `ref: {run_id, node_id}`，等转运到终态再往下走 |
| 人工确认只存在于演练 | 运行记录增加「等待人工确认」状态与确认接口 |
| 子图随父图保存 | 子图可作为独立模板版本被引用，运行时按版本下发，保证可追溯 |

AGV 这一块已经落地：后端的工站群配置、新松调度系统适配、转运状态机与回调入口见 [2026-12-14-agv-transport-integration.md](2026-12-14-agv-transport-integration.md)。新建流程时先选工站群，节点库只列出群里的工站。

## 8. 代码位置

```text
frontend/src/
  pages/MultiStationTemplatesPage.jsx      流程列表
  pages/MultiStationCanvasPage.jsx         父图 / 子图画板、右键菜单、导入模板、模拟演练
  components/multiStation/msCanvasNodes.js 节点类型、选项与常量
  components/multiStation/msCanvasModel.js 图规则、校验、节点库
  components/multiStation/msRegistry.js    节点登记项（标题摘要、表单、卡片徽标）
  components/multiStation/MsNodeForm.jsx   各类节点的配置表单
  components/multiStation/StationNodeBadge.jsx 设备工站卡片的子流程状态与入口
  services/multiStationStore.js            本地存储与演示模板
```

画布内核 `canvasKit` 为此补充了三项通用能力：节点右键 / 双击 / 空白点击回调、`CardBadge` 卡片徽标槽位、运行态高亮类名。

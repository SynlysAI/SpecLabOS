# AGV 转运接入（中科新松调度系统）

> 状态：后端已完成并联调通过（分支 `feature/multi-station-orchestration`）。真机联调等厂商给出机器人类型、工站名称等取值后进行。

依据：《中科新松 ARV 调度接口 http/json 接口文档 V1.1》（`docs/中科新松http接口_20261013_新增上报任务取消.pdf`）与厂商的后续确认。

## 1. 厂商确认过的约定

- **工站位置不用平台管**：点位信息由调度系统那边按工站配置好，平台下发转运时只给**起点、终点的工站名称**，小车按名称找到位置。
- 因此一个工站群要配置的是：这个群有哪些设备工站、每台工站在调度系统里登记的名称、群里的 AGV 小车、调度系统地址。

接口文档里的两条通用约定：

- 响应的 `Result` 是字符串 `"true"` / `"false"`，不是布尔值。
- 字段说明里没有“保留”字样的都不能为空，请求按示例把字段带全，没有值的给空串或空数组。

## 2. 用到的接口

| 方向 | 接口 | 用途 |
| --- | --- | --- |
| 平台 → 调度 | `task_add` | 下发一取一送任务 |
| 平台 → 调度 | `task_delete` | 超时或人工终止时删除任务 |
| 调度 → 平台 | `task_arrive_target` | 到达取料点 / 放料点，推进进度 |
| 调度 → 平台 | `robot_permiss_start_action` | 调度到点后等平台放行车载动作；现阶段固定放行 |
| 调度 → 平台 | `check_cargo_rfid` | 货物比对；没有读卡器时按载具编号比对通过 |
| 调度 → 平台 | `task_finish` | 子任务完成，转运步的终态依据 |
| 调度 → 平台 | `task_cancel` | 任务被删除，终态之一 |
| 调度 → 平台 | `report_robot_status` | 小车状态、电量、报警 |

暂未对接：`task_priority`、`task_target`、`task_permission`、`task_info`、`task_arrive_target_pre`、`task_close_door`、`task_pm`。其中预到达、料位上报、关门口三个回调平台会照单收下并回成功，不会让调度系统卡住。

## 3. 一次转运怎么走

一次转运 = 一次 `task_add`，带一到两个子任务，每个子任务有独立的任务编号：

| 动作 | 子任务 |
| --- | --- |
| 取料并送达 `deliver` | 取料（`goal_action=1`，起点工站）+ 放料（`goal_action=2`，终点工站） |
| 仅取料 `pickup` | 只有取料 |
| 仅放料 `dropoff` | 只有放料 |

```text
平台（父图走到 AGV 节点）                调度系统                  小车
  │ task_add {取: 起点工站名称, 放: 终点工站名称} │                       │
  │──────────────────────────────────────────▶│ 派车                  │
  │◀──────────── Result:"true" ───────────────│                       │
  │◀── task_arrive_target（到达取料点）───────│──────── 前往起点 ───▶│
  │◀── robot_permiss_start_action ────────────│          取料         │
  │─── Result:"true" ────────────────────────▶│                       │
  │◀── task_finish（取料完成）────────────────│──────── 前往终点 ───▶│
  │◀── robot_permiss_start_action ────────────│          放料         │
  │◀── task_finish（放料完成）────────────────│  → 本节点结束         │
```

转运状态：`PENDING → SUBMITTED → PICKING → PICKED → DELIVERING → SUCCEEDED`；异常分支 `FAILED`（调度系统不受理）、`CANCELING → CANCELED`（平台取消、超时，或调度系统侧删除）。回调先后顺序颠倒不会把状态推错：状态始终由子任务状态推导。

终态判定：

- 成功：最后一个子任务 `task_finish` 且 `finish_type=1`；`finish_type=2`（人工强制完成）算成功但留告警。
- 失败：`task_add` 返回 `Result:"false"`。
- 取消：收到 `task_cancel`。超时后平台调 `task_delete`，一直等不到确认（默认 300 秒）按已取消处理并留告警。

## 4. 配置

工站群配置在 `config/station_groups.yaml`（样例 `config/station_groups.example.yaml`，真实配置不入库，重启后端生效）：

| 配置项 | 说明 |
| --- | --- |
| `groups.<工站群>.scheduler` | 调度系统厂商与地址，新松默认端口 9999 |
| `groups.<工站群>.agvs` | 小车，键是小车编号（`AGV_serial`），`robot_type` 由厂商提供 |
| `groups.<工站群>.default_agv_serial` | 公共小车 |
| `groups.<工站群>.stations` | 设备工站，键是平台设备标识，`name` 是调度系统里登记的工站名称 |
| `groups.<工站群>.stations.<工站>.agv_serial` | 工站自带的小车，不填用公共小车 |
| `groups.<工站群>.stations.<工站>.pick` / `drop` | 点位、料口、操作码等补充参数，通常不用配 |

调度系统回调平台的地址，二选一告诉厂商配置到调度系统里：

- `http://<平台地址>:<端口>/api/agv/callbacks/<工站群>/<接口名>`
- `http://<平台地址>:<端口>/api/v1/xinsong/<接口名>`（新松文档里的原始路径；只配了一个工站群时可直接用，多个工站群时按任务编号自动归属）

回调不走平台登录。调度系统侧的调用方没有鉴权，只适合内网；配置了 `scheduler.callback_token_env` 时要求请求头带 `X-AGV-Token`。

## 5. 平台接口

| 接口 | 说明 |
| --- | --- |
| `GET /api/agv/station-groups` | 工站群：工站、小车与它们的实时状态 |
| `POST /api/agv/transports` | 下发一次转运，需要对起终点工站的控制权限 |
| `GET /api/agv/transports`、`GET /api/agv/transports/{id}` | 转运记录，含状态、告警与事件流水 |
| `POST /api/agv/transports/{id}/cancel` | 取消转运 |

下发时可以带 `ref: {run_id, node_id}`，父图运行器接入后用它把转运关到具体的运行和节点上。

## 6. 代码位置

```text
backend/app/agv/
  config.py     工站群配置模型与读取
  registry.py   进程内的工站群配置表
  xinsong.py    新松接口适配：请求构造、结果判定、回调解析
  repository.py 转运记录与小车状态的 Mongo 仓储
  service.py    转运服务：下发、回调状态机、取消、超时扫描
backend/app/api/routes/agv.py     平台接口与回调入口
backend/app/runners/agv_transport_sweeper.py  超时扫描线程
backend/mock_devices/xinsong_scheduler.py     调度系统模拟服务
```

## 7. 联调

没有真实小车时用模拟调度系统走通全流程：

```powershell
# 1. 按样例准备 config/station_groups.yaml，调度系统地址指向本机 9999
# 2. 启动模拟调度系统（在 backend 目录下），回调地址指向平台
conda run -n SpecLabOS python -m mock_devices.xinsong_scheduler --port 9999 --callback http://127.0.0.1:8010/api/agv/callbacks/lab_a
# 3. 启动后端与前端，在多工站画布的 AGV 节点里点「真实下发这一步」
```

模拟服务收到任务后按“到取料点 → 请求放行 → 比对货物 → 取料完成 → 到放料点 → … → 放料完成”逐步回调平台；收到删除任务后回调 `task_cancel`。

## 8. 仍需向厂商确认

1. `robot_type`、`cargo_type` 的取值；工站名称在调度系统里的登记方式。
2. 只传工站名称时，接口文档里标为必填的 `target`（地图点位编号）与 `option_code` 是否确实可以不带（现在是没配就不传）。
3. `AGV_serial` 传什么值表示“不指定车、由调度分配”。
4. 没有任务失败 / 异常回调：小车故障、长时间被挡怎么通知平台。
5. 没有任务状态查询接口：平台重启后无法向调度系统核对任务是否还在执行。
6. `report_robot_status` 的 `status` 数值与“空闲 / 运行 / 充电 / 离线”的对照表。
7. 没有“空车移动到指定点”的接口，原型里的「回待命点」动作暂不可用。
8. `finish_type=2`「人工强制完成」的触发场景。

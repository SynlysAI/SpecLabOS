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
| `auth.token_env` | 存放访问令牌的环境变量名；留空时不校验（仅限开发环境），填了变量名但环境变量未设置时启动失败 |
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
- 鉴权：`Authorization: Bearer <令牌>` 或 `X-API-Key: <令牌>`。`auth.token_env` 留空时不校验，仅限开发环境；填了变量名但环境变量没有设置时，网关启动失败并提示。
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

1. 复制 `devices/_template/`，改目录名。模板里没有 `tests/` 目录，自己建一个，可以参考 `devices/raman/tests/`。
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

设备包的写法是否合规由标准一致性测试把关。在 `tests/test_conformance.py` 的 `TARGETS` 里为你的设备包登记一行：用该文件里的 `_target` 打包，依次是包目录、一个用来验证下发的任务类型和它的参数；设备包如果有耗时任务、必然失败的任务、会产生结果文件的任务，也一并登记，没有的留空，对应用例会跳过：

```python
pytest.param(
    _target(
        ROOT_DIR / "devices" / "<包名>",
        "<任务类型>",
        {<参数>},
        long_task=("<耗时任务类型>", {<参数>}),
        failing_task=("<必然失败的任务类型>", {<参数>}),
        files_task=("<会产生结果文件的任务类型>", {<参数>}),
    ),
    id="<包名>",
),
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
- **优雅关闭**：网关正常关闭（Ctrl+C 或服务停止）时会先向在跑的任务发停止请求（设备包登记了 `on_stop` 才会调设备的停止接口），再等待；被强杀或断电时来不及发，这些任务由下次启动标为失败。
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

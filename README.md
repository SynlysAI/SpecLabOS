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

- 已可用的后端占位接口：
  - `GET /api/devices`
  - `GET /api/workflows`
  - `GET /api/workflow-runs`
  - `GET /api/workflow-runs/{run_id}`
  - `GET /api/logs`
- 当前前端页面会优先请求这些接口。
- 当接口不可用或字段尚未完全对齐时，页面会回退到前端内置示例数据，并显示提示信息。

## SmartAccess 模板中心

SpecLabOS 提供独立的 SmartAccess 模板中心，用于接收 SmartAccess 桌面端发布的 workflow 模板，并发起远程运行任务。

- 模板发布接口：`POST /api/smartaccess/templates/publish`
- 设备图片上传接口：`POST /api/smartaccess/device-images`（multipart：`file` + `source_device_id`）
- 视图截图上传接口：`POST /api/smartaccess/devices/{device_id}/view-images`（multipart：`file` + `view_id` + `anchors_revision`）
- 模板查看入口：前端“SmartAccess 模板”页
- 运行状态回传：`POST /api/smartaccess/runs/{run_id}/events`
- RabbitMQ exchange：`smartaccess.commands`
- RabbitMQ routing key：`device.{smartaccess_node_id}.run.requested`
- 设备队列建议：`smartaccess.device.{smartaccess_node_id}.commands`

`config.yaml` 中配置 `smartaccess.api_token` 后，SmartAccess HTTP 接口会要求请求携带 `Authorization: Bearer <token>`。平台发起运行时，后端创建 `smartaccess_runs` 记录，并通过 RabbitMQ 把任务投递给指定 `smartaccess_node_id` 的 SmartAccess worker。

`smartaccess_node_id` 表示安装并运行 SmartAccess worker 的执行端电脑 ID；`target_device_id` 表示该电脑控制的目标设备或目标软件，例如 `vpn软件`、`weixin`。任务运行列表中的“目标设备”展示 `target_device_id`，“执行端”展示 `smartaccess_node_id`。

SmartAccess 桌面端可在设备接入页为每台设备选择展示图片，点「发布」时连同锚点配置一起上传；展示图在设备监控页的 SmartAccess 设备行展示。发布时还会把每个视图的校准截图（与锚点区域同一参考系的画面）一并上传，画布编排时点视图旁的预览按钮即可看到截图和锚点框的位置，直接在图上点选锚点。

执行端上传的展示图与视图截图存放在 MinIO（与 SmartDataHub 共用 bucket，放在 `smartaccess/device-images/`、`smartaccess/view-images/` 前缀下，不登记为数据资产），元数据存 MongoDB，经 `GET /api/device-images/{存储名}?v={内容哈希}` 读出；升级前已落在 `device_images.image_dir` 的旧图片在对象缺失时仍回退读取。`device_images.image_dir` 现在只用于内置设备类型图。

### 画布编排（云端创建工作流）

SmartAccess 模板页新增「新建」入口，进入全屏画板用拖拽方式编排工作流：

- 画板基于 React Flow，节点即动作（单击 / 双击 / 输入 / 快捷键 / 回车 / OCR / 等待），连线为单链结构（每个节点一入一出）；点击节点卡片展开参数表单，再次点击收纳。
- 新建第一步选择设备：只有发布过锚点配置的 SmartAccess 设备可选（站端发布设备时会把 `anchors.yaml` 一并上传）。
- 节点表单里选好视图后，点视图旁的预览按钮可查看该视图的校准截图：该视图下的锚点按区域叠加成框，当前选中的锚点高亮，点截图里的框或右侧列表即可切换锚点（只读查看时仅展示）。
- 保存前先本地校验，再调 `POST /api/smartaccess/canvas/validate` 按设备锚点校验；模板按 `source=web` 保存为云端模板，版本不可覆盖，保存即新版本。
- 站端模板在平台上只读查看，可「另存为云端副本」继续编辑；含画布无法表达字段的模板禁用另存。
- 云端模板经既有的 `create_run` 下发；SmartAccess 站端会自动拉取云端模板内容到本地（`workspace/templates_cloud/`），按本机锚点校验后可直接在模板页运行，消费任务前同样有校验闸（模板过期、锚点配置缺失、锚点不匹配均拒绝并回传）。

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

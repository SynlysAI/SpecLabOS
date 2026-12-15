import { DEVICE_CANVAS_FORMAT, actionSuffix } from "./deviceCanvasNodes";
import { LAYOUT_GAP, LAYOUT_Y } from "../canvasKit/graphRules";

/** 演示设备的类型标识，与 devices/demo/device.yaml 的 device_type 一致。 */
export const DEMO_DEVICE_TYPE = "DemoAnalyzer";

/** 演示模板的标识、版本与名称；重复载入时同版本覆盖。 */
export const DEMO_TEMPLATE_ID = "demo-standard-lifecycle";
export const DEMO_TEMPLATE_VERSION = "1.0.0";
export const DEMO_TEMPLATE_NAME = "演示：标准任务生命周期";
export const DEMO_TEMPLATE_REMARK =
  "基于演示设备 demo 包生成，走完下发（仅创建）→ 查询 → 启动 → 等待 → 查询 → 取结果 → 导出报告 → 取文件。";

/** 耗时任务的运行秒数：留出足够时间在运行中查询状态。 */
const LONG_RUN_SECONDS = 10;
/** 启动后等多久再查「运行中」状态。 */
const WAIT_BEFORE_RUNNING_STATUS = 3;
/** 再等多久让任务跑完。 */
const WAIT_UNTIL_DONE = 10;

/**
 * 按能力键最后一段在能力目录里找一个动作。
 *
 * Args:
 *     catalog: 设备能力目录。
 *     suffix: 标准动作名，如 task_start。
 *
 * Returns:
 *     动作定义；找不到时为 null。
 */
function findBySuffix(catalog, suffix) {
  return (
    (catalog?.actions || []).find((item) => actionSuffix(item.action_key) === suffix) ||
    null
  );
}

/**
 * 构造一个能力节点。
 *
 * Args:
 *     id: 节点 ID，也是运行时的步骤 ID，被其它节点用 ${id.task_id} 引用。
 *     index: 在链上的序号，决定横坐标。
 *     deviceKey: 设备标识。
 *     actionKey: 能力键。
 *     displayName: 卡片上显示的步骤名。
 *     params: 参数。
 *     description: 步骤说明。
 *
 * Returns:
 *     画布节点。
 */
function capabilityNode(id, index, deviceKey, actionKey, displayName, params, description) {
  return {
    id,
    type: "capability",
    position: { x: LAYOUT_GAP * (index + 1), y: LAYOUT_Y },
    data: { deviceKey, actionKey, displayName, params, description },
  };
}

/**
 * 构造一个等待节点。
 *
 * Args:
 *     id: 节点 ID。
 *     index: 在链上的序号。
 *     seconds: 等待秒数。
 *
 * Returns:
 *     画布节点。
 */
function waitNode(id, index, seconds) {
  return {
    id,
    type: "wait",
    position: { x: LAYOUT_GAP * (index + 1), y: LAYOUT_Y },
    data: { waitSeconds: seconds },
  };
}

/**
 * 生成演示模板的画布图：在演示设备上走完标准任务生命周期。
 *
 * 链路：下发长任务（仅创建）→ 查询状态（未启动）→ 启动 → 等待 → 查询状态（运行中）
 * → 等待 → 查询状态（已完成）→ 取结果 → 导出报告（等待完成）→ 取文件清单。
 * 控制、查询节点的 task_id 都用参数引用 ${节点ID.task_id} 从上一步拿，不写死。
 *
 * Args:
 *     deviceKey: 演示设备的标识。
 *     catalog: 演示设备的能力目录。
 *
 * Returns:
 *     画布图 { format, device_key, nodes, edges }；目录里缺少需要的动作或任务类型时为 null。
 */
export function buildDemoWorkflow(deviceKey, catalog) {
  const create = findBySuffix(catalog, "task_create");
  const start = findBySuffix(catalog, "task_start");
  const status = findBySuffix(catalog, "task_status");
  const results = findBySuffix(catalog, "task_results");
  const files = findBySuffix(catalog, "task_files");
  const taskTypes = new Set((catalog?.task_types || []).map((item) => item.task_type));
  const ready =
    create &&
    start &&
    status &&
    results &&
    files &&
    taskTypes.has("long_run") &&
    taskTypes.has("export_report");
  if (!ready) {
    return null;
  }

  const longTaskRef = "${demo-create.task_id}";
  const reportTaskRef = "${demo-export.task_id}";
  const nodes = [
    capabilityNode(
      "demo-create",
      0,
      deviceKey,
      create.action_key,
      "下发长任务（仅创建）",
      {
        task_type: "long_run",
        params: { seconds: LONG_RUN_SECONDS },
        auto_start: false,
        wait_until_done: false,
      },
      "创建一个 10 秒的耗时任务，但不自动启动、也不等待，返回任务 ID 供后面几步引用"
    ),
    capabilityNode(
      "demo-status-created",
      1,
      deviceKey,
      status.action_key,
      "查询状态 · 未启动",
      { task_id: longTaskRef },
      "此时任务应是 CREATED"
    ),
    capabilityNode(
      "demo-start",
      2,
      deviceKey,
      start.action_key,
      "启动任务",
      { task_id: longTaskRef },
      "把刚才创建的任务启动起来"
    ),
    waitNode("demo-wait-running", 3, WAIT_BEFORE_RUNNING_STATUS),
    capabilityNode(
      "demo-status-running",
      4,
      deviceKey,
      status.action_key,
      "查询状态 · 运行中",
      { task_id: longTaskRef },
      "此时任务应是 RUNNING，带进度"
    ),
    waitNode("demo-wait-done", 5, WAIT_UNTIL_DONE),
    capabilityNode(
      "demo-status-done",
      6,
      deviceKey,
      status.action_key,
      "查询状态 · 已完成",
      { task_id: longTaskRef },
      "此时任务应是 COMPLETED"
    ),
    capabilityNode(
      "demo-results",
      7,
      deviceKey,
      results.action_key,
      "取任务结果",
      { task_id: longTaskRef },
      "取回结构化结果"
    ),
    capabilityNode(
      "demo-export",
      8,
      deviceKey,
      create.action_key,
      "导出报告（等待完成）",
      {
        task_type: "export_report",
        params: { sample: "演示样品" },
        auto_start: true,
        wait_until_done: true,
      },
      "自动启动并等到完成，这个任务会生成两份结果文件"
    ),
    capabilityNode(
      "demo-files",
      9,
      deviceKey,
      files.action_key,
      "取结果文件清单",
      { task_id: reportTaskRef },
      "列出导出报告任务生成的文件"
    ),
  ];

  const chain = ["start", ...nodes.map((node) => node.id), "end"];
  const edges = chain.slice(0, -1).map((source, index) => ({
    id: `e-${source}-${chain[index + 1]}`,
    source,
    target: chain[index + 1],
  }));

  return {
    format: DEVICE_CANVAS_FORMAT,
    device_key: deviceKey,
    nodes: [
      { id: "start", type: "start", position: { x: 0, y: LAYOUT_Y }, data: {}, deletable: false },
      ...nodes,
      {
        id: "end",
        type: "end",
        position: { x: LAYOUT_GAP * (nodes.length + 1), y: LAYOUT_Y },
        data: {},
        deletable: false,
      },
    ],
    edges,
  };
}

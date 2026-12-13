/** API 设备画布的格式标识。 */
export const DEVICE_CANVAS_FORMAT = "device-canvas/v1";

/** 各分组的强调色。 */
export const KIND_COLORS = {
  legacy: "#0d4f8c",
  task: "#0d4f8c",
  control: "#c2410c",
  query: "#6d28d9",
  wait: "#0f766e",
};

/** 等待节点的默认等待时长（秒）。 */
export const WAIT_SECONDS_DEFAULT = 10;

const CONTROL_SUFFIXES = ["task_start", "task_pause", "task_resume", "task_stop"];
const QUERY_SUFFIXES = ["task_status", "task_results", "task_files", "device_status"];
/** 设备信息里的动作声明与能力键最后一段的对应关系。 */
const SUPPORTED_ACTION_BY_SUFFIX = {
  task_start: "task.start",
  task_pause: "task.pause",
  task_resume: "task.resume",
  task_stop: "task.stop",
};

/**
 * 取能力键的最后一段。
 *
 * Args:
 *     actionKey: 能力键，如 demo.task_create。
 *
 * Returns:
 *     标准动作名，如 task_create。
 */
export function actionSuffix(actionKey) {
  return String(actionKey || "").split(".").pop();
}

/**
 * 在能力目录里找一个动作。
 *
 * Args:
 *     catalog: 设备能力目录。
 *     actionKey: 能力键。
 *
 * Returns:
 *     动作定义；找不到时为 null。
 */
export function findAction(catalog, actionKey) {
  return (catalog?.actions || []).find((item) => item.action_key === actionKey) || null;
}

/**
 * 在能力目录里找一个任务类型。
 *
 * Args:
 *     catalog: 设备能力目录。
 *     taskType: 任务类型标识。
 *
 * Returns:
 *     任务类型定义；找不到时为 null。
 */
export function findTaskType(catalog, taskType) {
  return (catalog?.task_types || []).find((item) => item.task_type === taskType) || null;
}

/**
 * 判断节点是不是标准设备的任务节点。
 *
 * Args:
 *     catalog: 设备能力目录。
 *     data: 节点数据。
 *
 * Returns:
 *     设备是标准接口设备且动作是下发任务时为 true。
 */
export function isTaskNode(catalog, data) {
  return Boolean(catalog?.standard) && actionSuffix(data?.actionKey) === "task_create";
}

/**
 * 取参数定义里带默认值的字段。
 *
 * Args:
 *     schema: JSON Schema。
 *
 * Returns:
 *     默认值组成的对象。
 */
function schemaDefaults(schema) {
  const defaults = {};
  Object.entries(schema?.properties || {}).forEach(([name, definition]) => {
    if (definition.default !== undefined) {
      defaults[name] = definition.default;
    }
  });
  return defaults;
}

/**
 * 构造能力节点的节点数据。
 *
 * Args:
 *     catalog: 设备能力目录。
 *     action: 动作定义，可为空。
 *     displayName: 卡片上显示的步骤名称。
 *     params: 参数初值。
 *
 * Returns:
 *     能力节点的节点数据。
 */
function createCapabilityData(catalog, action, displayName, params) {
  return {
    deviceKey: catalog?.device_key || "",
    actionKey: action?.action_key || "",
    displayName,
    params,
    description: "",
  };
}

/**
 * 构造任务节点的节点数据：参数里带任务类型、任务参数与等待策略的默认值。
 *
 * Args:
 *     catalog: 设备能力目录。
 *     action: 下发任务的动作定义，可为空。
 *     taskType: 任务类型定义，可为空。
 *
 * Returns:
 *     任务节点的节点数据。
 */
function createTaskData(catalog, action, taskType) {
  return createCapabilityData(
    catalog,
    action,
    taskType?.name || taskType?.task_type || action?.name || "下发任务",
    {
      task_type: taskType?.task_type || "",
      params: schemaDefaults(taskType?.params_schema),
      auto_start: true,
      wait_until_done: true,
      poll_interval_seconds: 5,
      timeout_seconds: 3600,
      stop_on_timeout: true,
    }
  );
}

/**
 * 按动作定义构造节点库条目，参数初值取自参数定义里的默认值。
 *
 * Args:
 *     catalog: 设备能力目录。
 *     action: 动作定义。
 *     icon: 条目图标名。
 *     color: 条目强调色。
 *
 * Returns:
 *     节点库条目。
 */
function actionItem(catalog, action, icon, color) {
  return {
    key: action.action_key,
    type: "capability",
    data: createCapabilityData(
      catalog,
      action,
      action.name,
      schemaDefaults(action.parameter_schema)
    ),
    label: action.name,
    description: action.description || action.action_key,
    icon,
    color,
  };
}

/**
 * 按能力键的最后一段找一个动作。
 *
 * Args:
 *     catalog: 设备能力目录。
 *     suffix: 标准动作名。
 *
 * Returns:
 *     动作定义；找不到时为 null。
 */
function findBySuffix(catalog, suffix) {
  return (
    (catalog?.actions || []).find(
      (item) => actionSuffix(item.action_key) === suffix
    ) || null
  );
}

/**
 * 构造「控制」分组的节点库条目，只保留设备声明支持的动作。
 *
 * Args:
 *     catalog: 设备能力目录。
 *
 * Returns:
 *     节点库条目列表。
 */
function buildControlItems(catalog) {
  return CONTROL_SUFFIXES.filter((suffix) =>
    (catalog.supported_actions || []).includes(SUPPORTED_ACTION_BY_SUFFIX[suffix])
  )
    .map((suffix) => findBySuffix(catalog, suffix))
    .filter(Boolean)
    .map((action) => actionItem(catalog, action, "control", KIND_COLORS.control));
}

/**
 * 构造「查询」分组的节点库条目。
 *
 * Args:
 *     catalog: 设备能力目录。
 *
 * Returns:
 *     节点库条目列表。
 */
function buildQueryItems(catalog) {
  return QUERY_SUFFIXES.map((suffix) => findBySuffix(catalog, suffix))
    .filter(Boolean)
    .map((action) => actionItem(catalog, action, "query", KIND_COLORS.query));
}

/**
 * 按设备能力目录构造节点库的分组。
 *
 * 历史接口设备只有一组「设备能力」；标准接口设备分任务、控制、查询三组，
 * 任务组里每个任务类型一个节点。两种设备都另有一个「等待」节点。
 *
 * Args:
 *     catalog: 设备能力目录。
 *
 * Returns:
 *     节点库分组列表，空分组不返回。
 */
export function buildPaletteGroups(catalog) {
  const groups = [];
  if (catalog?.standard) {
    const createAction = findBySuffix(catalog, "task_create");
    const taskItems = (catalog.task_types || []).map((taskType) => ({
      key: `task:${taskType.task_type}`,
      type: "capability",
      data: createTaskData(catalog, createAction, taskType),
      label: taskType.name || taskType.task_type,
      description: "下发任务，默认等到完成再继续",
      icon: "task",
      color: KIND_COLORS.task,
    }));
    if (!taskItems.length && createAction) {
      taskItems.push({
        key: "task:create",
        type: "capability",
        data: createTaskData(catalog, createAction, null),
        label: createAction.name,
        description: "设备信息暂不可用，任务类型与参数手填",
        icon: "task",
        color: KIND_COLORS.task,
      });
    }
    groups.push({ key: "task", label: "任务", color: KIND_COLORS.task, items: taskItems });
    groups.push({
      key: "control",
      label: "控制",
      color: KIND_COLORS.control,
      items: buildControlItems(catalog),
    });
    groups.push({
      key: "query",
      label: "查询",
      color: KIND_COLORS.query,
      items: buildQueryItems(catalog),
    });
  } else {
    groups.push({
      key: "legacy",
      label: "设备能力",
      color: KIND_COLORS.legacy,
      items: (catalog?.actions || []).map((action) =>
        actionItem(catalog, action, "capability", KIND_COLORS.legacy)
      ),
    });
  }
  groups.push({
    key: "wait",
    label: "等待",
    color: KIND_COLORS.wait,
    items: [
      {
        key: "wait",
        type: "wait",
        data: { waitSeconds: WAIT_SECONDS_DEFAULT },
        label: "等待",
        description: "固定等待一段时间",
        icon: "wait",
        color: KIND_COLORS.wait,
      },
    ],
  });
  return groups.filter((group) => group.items.length);
}

/**
 * 把参数值压成卡片上能放下的一段文本。
 *
 * Args:
 *     value: 参数值。
 *
 * Returns:
 *     一行文本。
 */
function formatValue(value) {
  if (Array.isArray(value)) {
    return "[…]";
  }
  if (value !== null && typeof value === "object") {
    return "{…}";
  }
  if (typeof value === "boolean") {
    return value ? "是" : "否";
  }
  return String(value);
}

/**
 * 构造能力节点卡片的标题与参数摘要。
 *
 * Args:
 *     catalog: 设备能力目录。
 *
 * Returns:
 *     摘要函数，入参是节点数据，返回 { title, detail }。
 */
export function createCapabilitySummarizer(catalog) {
  return (data) => {
    const actionKey = data?.actionKey || "";
    const title =
      data?.displayName || findAction(catalog, actionKey)?.name || "未选择动作";
    const params = data?.params || {};
    if (isTaskNode(catalog, data)) {
      const taskType = findTaskType(catalog, params.task_type);
      return {
        title,
        detail: [
          taskType?.name || params.task_type || "未选任务类型",
          params.wait_until_done === false ? "仅创建" : "等待完成",
        ].join(" · "),
      };
    }
    if (catalog?.standard) {
      return {
        title,
        detail: params.task_id ? `任务 ${params.task_id}` : "",
      };
    }
    const entries = Object.entries(params).filter(
      ([, value]) => value !== undefined && value !== null && value !== ""
    );
    return {
      title,
      detail:
        entries
          .slice(0, 2)
          .map(([key, value]) => `${key}=${formatValue(value)}`)
          .join(" · ") || actionKey,
    };
  };
}

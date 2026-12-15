/** 多工站调度画布的格式标识与节点类型清单。 */
export const MULTI_STATION_FORMAT = "multi-station-canvas/v1";

/** 父图里的动作节点类型。 */
export const MS_ACTION_TYPES = ["station", "agv", "warehouse", "wait", "confirm"];

/** 全部节点类型，含起止。 */
export const MS_NODE_TYPES = ["start", "end", ...MS_ACTION_TYPES];

/** 各分组的强调色。 */
export const MS_COLORS = {
  station: "#0d4f8c",
  agv: "#c2410c",
  warehouse: "#a16207",
  wait: "#0f766e",
  confirm: "#6d28d9",
  start: "#0f766e",
  end: "#0f766e",
};

/** 仓库节点的默认名称。 */
export const WAREHOUSE_DEFAULT_NAME = "仓库";

/** 等待节点的默认等待时长（秒）。 */
export const WAIT_SECONDS_DEFAULT = 30;
/** 等待时长的上限（秒）。 */
export const MAX_WAIT_SECONDS = 86400;

/** AGV 转运动作的选项。 */
export const AGV_ACTIONS = [
  { value: "deliver", label: "取料并送达" },
  { value: "pickup", label: "仅取料" },
  { value: "dropoff", label: "仅下料" },
  { value: "return_home", label: "回待命点" },
];

/** AGV 归属的选项。 */
export const AGV_OWNERS = [
  { value: "source_station", label: "起点工站自带" },
  { value: "target_station", label: "终点工站自带" },
  { value: "shared", label: "公共 AGV" },
];

/** 超时后的处理方式。 */
export const TIMEOUT_POLICIES = [
  { value: "fail", label: "终止流程" },
  { value: "skip", label: "跳过继续" },
  { value: "manual", label: "转人工处理" },
];

/** 演练日志里用到的文案。 */
export const AGV_ACTION_LOGS = {
  deliver: "取料并送往下一段",
  pickup: "前往起点取料",
  dropoff: "载物前往终点下料",
  return_home: "返回待命点",
};

/**
 * 判断节点类型是否为多工站父图的动作节点。
 *
 * Args:
 *     type: 节点类型。
 *
 * Returns:
 *     是动作节点时为 true。
 */
export function isMsActionType(type) {
  return MS_ACTION_TYPES.includes(type);
}

/**
 * 判断节点类型能否作为 AGV 转运的起点或终点：设备工站与仓库可以。
 *
 * Args:
 *     type: 节点类型。
 *
 * Returns:
 *     可以作为转运端点时为 true。
 */
export function isTransferPointType(type) {
  return type === "station" || type === "warehouse";
}

/**
 * 取 AGV 归属的显示文案。
 *
 * Args:
 *     owner: 归属取值。
 *
 * Returns:
 *     显示文案。
 */
export function agvOwnerLabel(owner) {
  return AGV_OWNERS.find((item) => item.value === owner)?.label || "起点工站自带";
}

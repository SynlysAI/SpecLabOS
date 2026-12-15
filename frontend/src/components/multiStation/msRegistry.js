import { AGV_ACTIONS, MS_NODE_TYPES, WAIT_SECONDS_DEFAULT, agvOwnerLabel } from "./msCanvasNodes";
import MsNodeForm from "./MsNodeForm";
import StationNodeBadge from "./StationNodeBadge";

const DEFAULTS = { station: "设备工站", agv: "AGV 转运", warehouse: "仓库", wait: "等待", confirm: "人工确认" };

/**
 * 构造父图节点的标题与摘要。
 *
 * Args:
 *     node: 画布节点。
 *
 * Returns:
 *     含 title 与 detail 的对象。
 */
function summarize(node) {
  const data = node.data || {};
  switch (node.type) {
    case "station":
      return {
        title: data.displayName || data.deviceName || DEFAULTS.station,
        detail: data.deviceKey || "未选择设备",
      };
    case "agv": {
      const action = AGV_ACTIONS.find((item) => item.value === data.agvAction)?.label || "取料并送达";
      if (data.agvAction === "return_home") {
        return { title: data.displayName || DEFAULTS.agv, detail: `${action} · ${agvOwnerLabel(data.owner)}` };
      }
      return {
        title: data.displayName || DEFAULTS.agv,
        detail: `${data.sourceStationId || "上一步"} → ${data.targetStationId || "下一步"} · ${action}`,
      };
    }
    case "warehouse":
      return {
        title: data.displayName || DEFAULTS.warehouse,
        detail: data.description || "AGV 在这里取物料或送物料",
      };
    case "wait":
      return { title: DEFAULTS.wait, detail: `${data.waitSeconds ?? WAIT_SECONDS_DEFAULT} 秒` };
    case "confirm":
      return { title: data.title || DEFAULTS.confirm, detail: data.description || "等待人工确认后继续" };
    default:
      return { title: DEFAULTS[node.type] || node.type, detail: "" };
  }
}

/**
 * 构造多工站父图的节点登记项。
 *
 * Returns:
 *     节点登记项，键是节点类型。
 */
export function buildMsNodeMeta() {
  const meta = {
    start: { kind: "terminal", label: "开始", color: "#0f766e", icon: "start" },
    end: { kind: "terminal", label: "结束", color: "#0f766e", icon: "end" },
  };
  const kinds = {
    station: { color: "#0d4f8c", icon: "station", width: 420, badge: StationNodeBadge },
    agv: { color: "#c2410c", icon: "agv", width: 400 },
    warehouse: { color: "#a16207", icon: "warehouse", width: 400 },
    wait: { color: "#0f766e", icon: "wait", width: 300 },
    confirm: { color: "#6d28d9", icon: "human", width: 400 },
  };
  Object.entries(kinds).forEach(([type, item]) => {
    meta[type] = {
      kind: "action",
      label: DEFAULTS[type],
      color: item.color,
      icon: item.icon,
      showId: true,
      expandedWidth: item.width,
      summarize: (data, type) => summarize({ type, data }),
      FormComponent: MsNodeForm,
      ...(item.badge ? { CardBadge: item.badge } : {}),
    };
  });
  return meta;
}

/** 父图的全部节点类型。 */
export const MS_NODE_TYPE_LIST = MS_NODE_TYPES;

import * as kit from "../canvasKit/graphRules";
import {
  AGV_ACTIONS,
  MAX_WAIT_SECONDS,
  MS_COLORS,
  MULTI_STATION_FORMAT,
  WAIT_SECONDS_DEFAULT,
  WAREHOUSE_DEFAULT_NAME,
  isMsActionType,
  isTransferPointType,
} from "./msCanvasNodes";

/**
 * 生成父图里不重复的节点 ID，形如 step-3。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     prefix: ID 前缀。
 *
 * Returns:
 *     新节点 ID。
 */
function nextNodeId(nodes, prefix = "step") {
  let max = 0;
  (nodes || []).forEach((node) => {
    const match = new RegExp(`^${prefix}-(\\d+)$`).exec(node.id || "");
    if (match) {
      max = Math.max(max, Number(match[1]));
    }
  });
  return `${prefix}-${max + 1}`;
}

/**
 * 判断父图节点能否作为 AGV 转运的起点或终点：设备工站与仓库可以。
 *
 * Args:
 *     node: 画布节点。
 *
 * Returns:
 *     可以作为转运端点时为 true。
 */
export function isTransferPoint(node) {
  return isTransferPointType(node?.type);
}

/**
 * 构造多工站父图的图规则：单链顺序编排，节点 ID 就是步骤 ID。
 *
 * Returns:
 *     画布编辑器需要的图规则函数集合。
 */
export function createMsModel() {
  return {
    isActionType: isMsActionType,
    canConnect: kit.canConnect,
    applyConnection: kit.applyConnection,
    chainOrder: (nodes, edges) => kit.chainOrder(nodes, edges, isMsActionType),
    /**
     * 在链路末尾插入新节点。
     *
     * Args:
     *     nodes: 画布节点列表。
     *     edges: 画布连线列表。
     *     type: 节点类型。
     *     position: 落点坐标。
     *     data: 节点库预置的节点数据，可为空。
     *
     * Returns:
     *     含 nodes 与 edges 的新对象。
     */
    insertNode(nodes, edges, type, position, data) {
      const node = {
        id: nextNodeId(nodes),
        type,
        position,
        data: data || (type === "wait" ? { waitSeconds: WAIT_SECONDS_DEFAULT } : {}),
      };
      return kit.insertNodeAtEnd(nodes, edges, node, isMsActionType);
    },
    removeNode: (nodes, edges, nodeId) =>
      kit.removeNode(nodes, edges, nodeId, isMsActionType),
    applyDeletion: (nodes, edges, deletion) =>
      kit.applyDeletion(nodes, edges, deletion, isMsActionType),
    autoLayout: (nodes, edges) => kit.autoLayout(nodes, edges, isMsActionType),
    applySeq: (nodes, edges) => kit.applySeq(nodes, edges, isMsActionType),
    serialize: (nodes, edges) =>
      kit.serializeGraph({
        format: MULTI_STATION_FORMAT,
        deviceField: "name",
        deviceId: "",
        nodes,
        edges,
        isActionType: isMsActionType,
      }),
    buildInitialFlow: kit.buildInitialFlow,
    graphToFlow: (graph) =>
      kit.graphToFlow(graph, {
        isActionType: isMsActionType,
        prepareData: (_type, data) => ({ ...data }),
      }),
  };
}

/**
 * 取 AGV 节点实际生效的起终点：显式选择优先，没选时取链上相邻的设备工站或仓库。
 *
 * Args:
 *     node: AGV 节点。
 *     order: 按执行顺序排列的动作节点列表。
 *
 * Returns:
 *     含 sourceStationId 与 targetStationId 的对象，找不到时为空串。
 */
export function effectiveAgvEndpoints(node, order) {
  const data = node?.data || {};
  const fallback = defaultAgvEndpoints(node, order);
  return {
    sourceStationId: data.sourceStationId || fallback.sourceStationId,
    targetStationId: data.targetStationId || fallback.targetStationId,
  };
}

/**
 * 在浏览器里即时校验父图：链路完整性、设备工站是否选了设备、AGV 的起终点等。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *     catalog: 可选的设备工站范围，键是设备标识；设备不在这个范围里时报问题。
 *     options.groupMode: 为 true 时说明范围是所选工站群，提示文案相应调整。
 *
 * Returns:
 *     问题列表，每项含 node_id、field、message。
 */
export function validateMsGraph(nodes, edges, catalog, options = {}) {
  const issues = [];
  const { order, error } = kit.chainOrder(nodes, edges, isMsActionType);
  if (error) {
    issues.push({ node_id: error.nodeId, field: "", message: error.message });
    return issues;
  }
  order.forEach((node) => {
    const data = node.data || {};
    if (node.type === "station") {
      if (!data.deviceKey) {
        issues.push({ node_id: node.id, field: "deviceKey", message: "请选择设备工站" });
      } else if (catalog && !catalog[data.deviceKey]) {
        issues.push({
          node_id: node.id,
          field: "deviceKey",
          message: options.groupMode
            ? `工站 ${data.displayName || data.deviceKey} 不在所选工站群里，请从节点库重新选择`
            : `设备 ${data.deviceKey} 不存在或已被移除`,
        });
      }
    } else if (node.type === "agv") {
      const endpoints = effectiveAgvEndpoints(node, order);
      if (data.agvAction === "return_home") {
        issues.push({
          node_id: node.id,
          field: "agvAction",
          message: "调度系统接口暂不支持空车移动（回待命点），请改用其它转运动作",
        });
      } else {
        // 手动选了起终点时，所选节点必须是设备工站或仓库
        const byId = new Map(order.map((item) => [item.id, item]));
        if (data.sourceStationId && !isTransferPoint(byId.get(data.sourceStationId))) {
          issues.push({ node_id: node.id, field: "sourceStationId", message: "起点必须是设备工站或仓库" });
        }
        if (data.targetStationId && !isTransferPoint(byId.get(data.targetStationId))) {
          issues.push({ node_id: node.id, field: "targetStationId", message: "终点必须是设备工站或仓库" });
        }
        if (!endpoints.sourceStationId || !endpoints.targetStationId) {
          issues.push({
            node_id: node.id,
            field: "sourceStationId",
            message: "AGV 转运的起点与终点要各有一个设备工站或仓库，请调整位置或手动选择",
          });
        } else if (endpoints.sourceStationId === endpoints.targetStationId) {
          issues.push({
            node_id: node.id,
            field: "targetStationId",
            message: "起点与终点不能相同",
          });
        }
      }
      if (!AGV_ACTIONS.some((item) => item.value === data.agvAction)) {
        issues.push({ node_id: node.id, field: "agvAction", message: "请选择转运动作" });
      }
    } else if (node.type === "wait") {
      const seconds = Number(data.waitSeconds);
      if (!(seconds > 0) || seconds > MAX_WAIT_SECONDS) {
        issues.push({
          node_id: node.id,
          field: "waitSeconds",
          message: `等待时长需大于 0 且不超过 ${MAX_WAIT_SECONDS} 秒`,
        });
      }
    } else if (node.type === "warehouse") {
      if (!String(data.displayName || "").trim()) {
        issues.push({ node_id: node.id, field: "displayName", message: "请填写仓库名称" });
      }
    } else if (node.type === "confirm") {
      if (!String(data.title || "").trim()) {
        issues.push({ node_id: node.id, field: "title", message: "请填写确认事项" });
      }
    }
  });
  return issues;
}

/**
 * 计算某个 AGV 节点默认的起点与终点：取链上相邻的最近设备工站或仓库。
 *
 * Args:
 *     node: AGV 节点。
 *     order: 按执行顺序排列的动作节点列表。
 *
 * Returns:
 *     含 sourceStationId 与 targetStationId 的对象，找不到时对应项为空串。
 */
export function defaultAgvEndpoints(node, order) {
  const index = order.findIndex((item) => item.id === node.id);
  if (index < 0) {
    return { sourceStationId: "", targetStationId: "" };
  }
  const before = [...order.slice(0, index)].reverse().find(isTransferPoint);
  const after = order.slice(index + 1).find(isTransferPoint);
  return {
    sourceStationId: before?.id || "",
    targetStationId: after?.id || "",
  };
}

/**
 * 取小车的状态摘要，用于节点库与 AGV 节点表单。
 *
 * Args:
 *     agv: 工站群里的小车，status 是调度系统最近一次上报的状态，没上报过时为空。
 *
 * Returns:
 *     一行状态文本。
 */
export function describeAgvStatus(agv) {
  const status = agv?.status;
  if (!status) {
    return "状态未上报";
  }
  const parts = [`状态码 ${status.status ?? "--"}`];
  if (status.capacity_remain) {
    parts.push(`电量 ${status.capacity_remain}%`);
  }
  if (Array.isArray(status.error_data) && status.error_data.some((item) => String(item || "").trim())) {
    parts.push("有报警");
  }
  return parts.join(" · ");
}

/**
 * 按 AGV 归属找出执行转运的小车。
 *
 * Args:
 *     group: 所选工站群，未选时为 null。
 *     data: AGV 节点数据。
 *     endpoints: 生效的起终点，含 sourceStationId 与 targetStationId。
 *     nodeById: 节点 ID 到节点的映射。
 *
 * Returns:
 *     { agv, error, source, target }：agv 是小车，找不到时为 null，error 是原因；
 *     source、target 是起终点对应的节点（设备工站或仓库），找不到时为 null。
 */
export function resolveAgvForNode(group, data, endpoints, nodeById) {
  const pointOf = (nodeId) => {
    const node = nodeById?.get(nodeId);
    return isTransferPoint(node) ? node : null;
  };
  const source = pointOf(endpoints?.sourceStationId);
  const target = pointOf(endpoints?.targetStationId);
  if (!group) {
    return { agv: null, error: "未选择工站群，演练时不会调用调度系统", source, target };
  }
  const owner = data?.owner || "source_station";
  let serial = "";
  if (owner === "shared") {
    serial = group.default_agv_serial;
    if (!serial) {
      return { agv: null, error: "工站群没有配置公共小车", source, target };
    }
  } else {
    const side = owner === "source_station" ? "起点" : "终点";
    const point = owner === "source_station" ? source : target;
    if (!point) {
      return { agv: null, error: `找不到${side}`, source, target };
    }
    if (point.type === "warehouse") {
      return {
        agv: null,
        error: "仓库不自带小车，请把 AGV 归属改为「公共 AGV」或另一侧工站自带",
        source,
        target,
      };
    }
    const configured = (group.stations || []).find((item) => item.device_key === point.data?.deviceKey);
    serial = configured?.agv_serial || "";
    if (!serial) {
      return {
        agv: null,
        error: configured
          ? `工站「${point.data?.displayName || point.id}」没有配置自带小车`
          : `工站「${point.data?.displayName || point.id}」不在所选工站群里`,
        source,
        target,
      };
    }
  }
  const agv = (group.agvs || []).find((item) => String(item.serial) === String(serial));
  if (!agv) {
    return { agv: null, error: `工站群里没有编号为 ${serial} 的小车`, source, target };
  }
  return { agv, error: "", source, target };
}

/**
 * 构造节点库分组。
 *
 * Args:
 *     devices: 作为工站的设备列表；选了工站群时是群里的工站，否则是平台里的全部设备。
 *     group: 所选工站群，未选时为 null，用来显示小车状态。
 *
 * Returns:
 *     节点库分组列表。
 */
export function buildMsPaletteGroups(devices, group = null) {
  const agvSummary = (group?.agvs || [])
    .map((agv) => `${agv.name || agv.serial}：${describeAgvStatus(agv)}`)
    .join("；");
  return [
    {
      key: "stations",
      label: "设备工站",
      color: MS_COLORS.station,
      items: (devices || []).map((device) => ({
        key: `station:${device.key}`,
        type: "station",
        label: device.name || device.key,
        description: group
          ? `调度系统工站名：${device.stationName || device.name || device.key}`
          : `${device.category || "设备"} · ${device.location || "未设置位置"}`,
        icon: "station",
        data: {
          deviceKey: device.key,
          deviceKind: device.kind || "api",
          deviceName: device.name || device.key,
          stationName: device.stationName || "",
          displayName: device.name || device.key,
        },
      })),
    },
    {
      key: "logistics",
      label: "物流调度",
      color: MS_COLORS.agv,
      items: [
        {
          key: "agv",
          type: "agv",
          label: "AGV 转运",
          description: agvSummary || (group ? "工站群还没有配置小车" : "在工站与仓库之间转运样品或物料"),
          icon: "agv",
          data: {
            displayName: "AGV 转运",
            agvAction: "deliver",
            owner: group?.default_agv_serial ? "shared" : "source_station",
            timeoutSeconds: group?.default_timeout_seconds || 1800,
            onTimeout: "fail",
          },
        },
        {
          key: "warehouse",
          type: "warehouse",
          label: WAREHOUSE_DEFAULT_NAME,
          description: "原料仓、成品仓或暂存区，AGV 在这里取放物料",
          icon: "warehouse",
          data: { displayName: WAREHOUSE_DEFAULT_NAME, description: "" },
        },
      ],
    },
    {
      key: "flow",
      label: "流程控制",
      color: MS_COLORS.wait,
      items: [
        {
          key: "wait",
          type: "wait",
          label: "等待",
          description: "停留一段时间再继续",
          icon: "wait",
          data: { waitSeconds: WAIT_SECONDS_DEFAULT },
        },
        {
          key: "confirm",
          type: "confirm",
          label: "人工确认",
          description: "等待人工确认或交接后继续",
          icon: "human",
          data: { title: "人工确认", description: "" },
        },
      ],
    },
  ];
}

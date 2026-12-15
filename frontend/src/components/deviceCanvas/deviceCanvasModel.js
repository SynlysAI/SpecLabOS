import * as kit from "../canvasKit/graphRules";
import {
  DEVICE_CANVAS_FORMAT,
  WAIT_SECONDS_DEFAULT,
  findAction,
  isTaskNode,
} from "./deviceCanvasNodes";

/** 等待时长的上限（秒）。 */
export const MAX_WAIT_SECONDS = 86400;

/**
 * 判断节点类型是否为 API 设备画布的动作节点。
 *
 * Args:
 *     type: 节点类型。
 *
 * Returns:
 *     是能力节点或等待节点时为 true。
 */
export function isDeviceActionType(type) {
  return type === "capability" || type === "wait";
}

/**
 * 计算下一个步骤编号：已有编号的最大值加一。
 *
 * Args:
 *     nodes: 画布节点列表。
 *
 * Returns:
 *     下一个步骤编号。
 */
export function nextStepNumber(nodes) {
  let max = 0;
  (nodes || []).forEach((node) => {
    const match = /^step-(\d+)$/.exec(node.id || "");
    if (match) {
      max = Math.max(max, Number(match[1]));
    }
  });
  return max + 1;
}

/**
 * 构造 API 设备画布的图规则。节点 ID 就是步骤 ID，形如 step-3。
 *
 * Args:
 *     deviceKey: 画布所属的设备，写进画布 JSON 的 device_key。
 *
 * Returns:
 *     画布编辑器需要的图规则函数集合。
 */
export function createDeviceCanvasModel(deviceKey) {
  return {
    isActionType: isDeviceActionType,
    canConnect: kit.canConnect,
    applyConnection: kit.applyConnection,
    chainOrder: (nodes, edges) => kit.chainOrder(nodes, edges, isDeviceActionType),
    /**
     * 在链路末尾插入新节点，节点 ID 就是步骤 ID。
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
        id: `step-${nextStepNumber(nodes)}`,
        type,
        position,
        data: data || (type === "wait" ? { waitSeconds: WAIT_SECONDS_DEFAULT } : {}),
      };
      return kit.insertNodeAtEnd(nodes, edges, node, isDeviceActionType);
    },
    removeNode: (nodes, edges, nodeId) =>
      kit.removeNode(nodes, edges, nodeId, isDeviceActionType),
    applyDeletion: (nodes, edges, deletion) =>
      kit.applyDeletion(nodes, edges, deletion, isDeviceActionType),
    autoLayout: (nodes, edges) => kit.autoLayout(nodes, edges, isDeviceActionType),
    // 这张画布的卡片右上角显示的是步骤 ID 而不是执行序号，所以不写 data.seq
    applySeq: (nodes) => nodes,
    serialize: (nodes, edges) =>
      kit.serializeGraph({
        format: DEVICE_CANVAS_FORMAT,
        deviceField: "device_key",
        deviceId: deviceKey,
        nodes,
        edges,
        isActionType: isDeviceActionType,
      }),
    buildInitialFlow: kit.buildInitialFlow,
    graphToFlow: (graph) =>
      kit.graphToFlow(graph, {
        isActionType: isDeviceActionType,
        prepareData: (_type, data) => ({ ...data }),
      }),
  };
}

/**
 * 判断参数值算不算没填。
 *
 * Args:
 *     value: 参数值。
 *
 * Returns:
 *     没填时为 true；空数组和空对象也算没填，与服务端口径一致。
 */
function isEmpty(value) {
  if (value === undefined || value === null) {
    return true;
  }
  if (typeof value === "string") {
    return !value.trim();
  }
  if (Array.isArray(value)) {
    return value.length === 0;
  }
  if (typeof value === "object") {
    return Object.keys(value).length === 0;
  }
  return false;
}

/**
 * 在浏览器里做即时校验：链路完整性、动作是否仍在能力目录、必填项、引用是否靠前。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *     catalog: 设备能力目录。
 *
 * Returns:
 *     问题列表，每项含 node_id、field、message。
 */
export function localValidate(nodes, edges, catalog) {
  const issues = [];
  const referenceTarget = /\$\{([A-Za-z0-9_\-]+)\./g;
  const { order, error } = kit.chainOrder(nodes, edges, isDeviceActionType);
  if (error) {
    issues.push({ node_id: error.nodeId, field: "", message: error.message });
    return issues;
  }
  const seen = new Set();
  order.forEach((node) => {
    const data = node.data || {};
    if (node.type === "wait") {
      const seconds = Number(data.waitSeconds);
      if (!(seconds > 0) || seconds > MAX_WAIT_SECONDS) {
        issues.push({
          node_id: node.id,
          field: "waitSeconds",
          message: `等待时长需大于 0 且不超过 ${MAX_WAIT_SECONDS} 秒`,
        });
      }
    } else {
      const action = findAction(catalog, data.actionKey);
      if (!action) {
        issues.push({ node_id: node.id, field: "actionKey", message: "请选择设备能力" });
      } else if (isTaskNode(catalog, data) && isEmpty(data.params?.task_type)) {
        issues.push({
          node_id: node.id,
          field: "params.task_type",
          message: "请填写任务类型",
        });
      } else {
        (action.parameter_schema?.required || []).forEach((name) => {
          if (isEmpty(data.params?.[name])) {
            issues.push({
              node_id: node.id,
              field: `params.${name}`,
              message: `请填写参数 ${name}`,
            });
          }
        });
      }
      const text = JSON.stringify(data.params || {});
      referenceTarget.lastIndex = 0;
      let match = referenceTarget.exec(text);
      while (match) {
        if (!seen.has(match[1])) {
          issues.push({
            node_id: node.id,
            field: "",
            message: `参数引用只能引用链上靠前的步骤：${match[1]} 不在其中`,
          });
        }
        match = referenceTarget.exec(text);
      }
    }
    seen.add(node.id);
  });
  return issues;
}

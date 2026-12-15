import {
  NODE_MIME,
  applyConnection,
  applyDeletion as applyDeletionByRule,
  applySeq as applySeqByRule,
  autoLayout as autoLayoutByRule,
  canConnect,
  chainOrder as chainOrderByRule,
  graphToFlow as graphToFlowByRule,
  insertNodeAtEnd as insertNodeByRule,
  nextNodeId,
  removeNode as removeNodeByRule,
  serializeGraph as serializeGraphByRule,
} from "../canvasKit/graphRules";
import {
  CANVAS_FORMAT,
  createNodeData,
  isActionType,
} from "./nodeLibrary.js";

export { NODE_MIME };

/** 工作流步骤里画布能够表达的字段；出现其他有值的字段时不允许另存为云端副本。 */
const EXPRESSIBLE_STEP_KEYS = new Set([
  "id",
  "anchor_id",
  "view_id",
  "action",
  "value",
  "input_mode",
  "increment_rule",
  "expected_text",
  "expected_candidates",
  "match_mode",
  "timeout_seconds",
  "poll_interval_seconds",
  "wait_seconds",
  "requires_confirmation",
]);

/**
 * 计算从开始到结束的单链上的动作节点顺序。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *
 * Returns:
 *     order 为按执行顺序排列的动作节点；不满足单链时 order 为空数组，error 含 nodeId 与 message。
 */
export const chainOrder = (nodes, edges) => chainOrderByRule(nodes, edges, isActionType);

export { canConnect, applyConnection };

/**
 * 在链路末尾（结束节点之前）插入一个新节点。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *     type: 动作类型。
 *     position: 新节点坐标。
 *
 * Returns:
 *     含 nodes 与 edges 的新对象。
 */
export function insertNodeAtEnd(nodes, edges, type, position) {
  return insertNodeByRule(
    nodes,
    edges,
    {
      id: nextNodeId(),
      type,
      position,
      data: createNodeData(type),
    },
    isActionType
  );
}

/**
 * 删除一个动作节点，并把它的前驱与后继连起来。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *     nodeId: 要删除的节点 ID。
 *
 * Returns:
 *     含 nodes 与 edges 的新对象。
 */
export function removeNode(nodes, edges, nodeId) {
  return removeNodeByRule(nodes, edges, nodeId, isActionType);
}

/**
 * 应用一次删除操作，被删除的节点由 removeNode 接回链路。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *     deletion: React Flow 的 onBeforeDelete 入参。
 *
 * Returns:
 *     含 nodes 与 edges 的新对象。
 */
export function applyDeletion(nodes, edges, deletion) {
  return applyDeletionByRule(nodes, edges, deletion, isActionType);
}

/**
 * 按链路顺序从左到右重新排布节点。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *
 * Returns:
 *     重新排布后的节点列表。
 */
export function autoLayout(nodes, edges) {
  return autoLayoutByRule(nodes, edges, isActionType);
}

/**
 * 给链上的动作节点写入执行序号。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *
 * Returns:
 *     新的节点列表；没有任何变化时返回原数组。
 */
export function applySeq(nodes, edges) {
  return applySeqByRule(nodes, edges, isActionType);
}

/**
 * 把运行时的画布状态序列化成可保存的画布 JSON。
 *
 * Args:
 *     deviceId: 设备 ID。
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *
 * Returns:
 *     符合 sa-canvas/v1 的画布 JSON。
 */
export function serializeGraph(deviceId, nodes, edges) {
  return serializeGraphByRule({
    format: CANVAS_FORMAT,
    deviceField: "device_id",
    deviceId,
    nodes,
    edges,
    isActionType,
  });
}

/**
 * 把保存的画布 JSON 还原成运行时状态，并补齐节点默认值。
 *
 * Args:
 *     graph: 画布 JSON。
 *
 * Returns:
 *     含 nodes 与 edges 的对象。
 */
export function graphToFlow(graph) {
  return graphToFlowByRule(graph, {
    isActionType,
    prepareData: (type, data) => ({ ...createNodeData(type), ...data }),
  });
}

/**
 * 返回设备的视图 ID 列表。
 *
 * Args:
 *     anchors: 设备锚点配置。
 *
 * Returns:
 *     视图 ID 列表；锚点全在顶层时返回 ["main"]。
 */
export function deviceViews(anchors) {
  const views = Array.isArray(anchors?.views) ? anchors.views : [];
  const ids = views.map((view) => String(view?.view_id || "")).filter(Boolean);
  if (ids.length) {
    return ids;
  }
  return Array.isArray(anchors?.anchors) && anchors.anchors.length ? ["main"] : [];
}

/**
 * 返回某个视图下的锚点列表。
 *
 * Args:
 *     anchors: 设备锚点配置。
 *     viewId: 视图 ID。
 *
 * Returns:
 *     锚点对象列表。
 */
export function anchorsForView(anchors, viewId) {
  const onlyObjects = (list) =>
    (Array.isArray(list) ? list : []).filter(
      (item) => item && typeof item === "object"
    );
  const views = Array.isArray(anchors?.views) ? anchors.views : [];
  const view = views.find((item) => String(item?.view_id || "") === String(viewId));
  if (view) {
    return onlyObjects(view.anchors);
  }
  if (!views.length && String(viewId) === "main") {
    return onlyObjects(anchors?.anchors);
  }
  return [];
}

/**
 * 在浏览器里做即时校验（必填项、锚点存在、链路完整）。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *     anchors: 设备锚点配置；为空时跳过锚点存在性检查。
 *
 * Returns:
 *     问题列表，每项含 node_id、field、message。
 */
export function localValidate(nodes, edges, anchors) {
  const issues = [];
  const { order, error } = chainOrder(nodes, edges);
  if (error) {
    issues.push({ node_id: error.nodeId, field: "", message: error.message });
    return issues;
  }
  if (!order.length) {
    issues.push({
      node_id: "",
      field: "",
      message: "画布上还没有动作节点，至少需要添加一个动作",
    });
    return issues;
  }
  order.forEach((node) => {
    const data = node.data || {};
    if (node.type === "wait") {
      if (!(Number(data.waitSeconds) > 0)) {
        issues.push({ node_id: node.id, field: "waitSeconds", message: "等待时长必须大于 0" });
      }
      return;
    }
    const viewId = data.viewId || "main";
    if (!data.anchorId) {
      issues.push({ node_id: node.id, field: "anchorId", message: "请选择锚点" });
    } else if (
      anchors &&
      !anchorsForView(anchors, viewId).some(
        (item) => String(item.id) === String(data.anchorId)
      )
    ) {
      issues.push({
        node_id: node.id,
        field: "anchorId",
        message: `锚点「${data.anchorId}」不在视图「${viewId}」中`,
      });
    }
    const needsValue =
      node.type === "hotkey" ||
      (node.type === "type" && data.inputMode !== "incrementing");
    if (needsValue && !String(data.value || "").trim()) {
      issues.push({
        node_id: node.id,
        field: "value",
        message: node.type === "type" ? "请填写输入值" : "请填写快捷键",
      });
    }
    if (
      node.type === "ocr" &&
      ["contains", "equals", "regex"].includes(data.matchMode) &&
      !String(data.expectedText || "").trim()
    ) {
      issues.push({
        node_id: node.id,
        field: "expectedText",
        message: "该匹配方式下期望文本必填",
      });
    }
  });
  return issues;
}

/**
 * 把工作流（站端模板或云端模板）铺成一行画布，用于只读展示或另存。
 *
 * Args:
 *     workflow: 工作流字典。
 *
 * Returns:
 *     nodes、edges，以及 unsupported（工作流是否含画布表达不了的内容）。
 */
export function workflowToGraph(workflow) {
  const steps = Array.isArray(workflow?.steps) ? workflow.steps : [];
  const nodes = [{ id: "start", type: "start", position: { x: 0, y: 200 }, data: {} }];
  const edges = [];
  let unsupported = false;
  let previousId = "start";
  steps.forEach((step, index) => {
    if (!isActionType(step?.action) || hasUnsupportedFields(step)) {
      unsupported = true;
      return;
    }
    const id = `n${index + 1}`;
    nodes.push({
      id,
      type: step.action,
      position: { x: (index + 1) * 340, y: 200 },
      data: stepToNodeData(step),
    });
    edges.push({ id: `e-${previousId}-${id}`, source: previousId, target: id });
    previousId = id;
  });
  nodes.push({
    id: "end",
    type: "end",
    position: { x: (steps.length + 1) * 340, y: 200 },
    data: {},
  });
  edges.push({ id: `e-${previousId}-end`, source: previousId, target: "end" });
  return { nodes, edges, unsupported };
}

/**
 * 判断工作流步骤是否含画布表达不了的字段。
 *
 * Args:
 *     step: 工作流步骤。
 *
 * Returns:
 *     含无法表达的内容时返回 true。
 */
function hasUnsupportedFields(step) {
  if (Array.isArray(step?.expected_text)) {
    return true;
  }
  return Object.keys(step || {}).some((key) => {
    if (EXPRESSIBLE_STEP_KEYS.has(key)) {
      return false;
    }
    const value = step[key];
    const empty =
      value === null ||
      value === undefined ||
      value === "" ||
      (Array.isArray(value) && value.length === 0);
    return !empty;
  });
}

/**
 * 把工作流步骤转换成节点数据（工作流契约字段到画布字段的逆映射）。
 *
 * Args:
 *     step: 工作流步骤。
 *
 * Returns:
 *     节点 data。
 */
function stepToNodeData(step) {
  const data = {
    waitSeconds: step.wait_seconds ?? 1,
    requiresConfirmation: Boolean(step.requires_confirmation),
  };
  if (step.action === "wait") {
    return data;
  }
  data.viewId = step.view_id || "main";
  data.anchorId = step.anchor_id || undefined;
  if (step.action === "type") {
    data.value = step.value ?? "";
    data.inputMode = step.input_mode || "free";
    if (step.increment_rule) {
      data.incrementRule = { ...step.increment_rule };
    }
  }
  if (step.action === "hotkey") {
    data.value = step.value ?? "";
  }
  if (step.action === "ocr") {
    data.matchMode = step.match_mode || "not_empty";
    data.expectedText = step.expected_text ?? "";
    if (Array.isArray(step.expected_candidates) && step.expected_candidates.length) {
      data.expectedCandidates = step.expected_candidates;
    }
    data.timeoutSeconds = step.timeout_seconds ?? 10;
    data.pollIntervalSeconds = step.poll_interval_seconds ?? 0.5;
  }
  return data;
}

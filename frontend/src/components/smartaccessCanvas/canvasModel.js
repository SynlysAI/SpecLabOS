import {
  CANVAS_FORMAT,
  NODE_META,
  createNodeData,
  isActionType,
} from "./nodeLibrary.js";

/** 从节点库拖拽时写入 dataTransfer 的类型标识。 */
export const NODE_MIME = "application/smartaccess-node";

/** 自动布局时相邻节点的水平间距（像素）。 */
export const LAYOUT_GAP = 340;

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

let nodeCounter = 0;

/**
 * 生成一个不会与已有节点冲突的新节点 ID。
 *
 * Returns:
 *     节点 ID。
 */
export function nextNodeId() {
  nodeCounter += 1;
  return `n_${Date.now().toString(36)}_${nodeCounter}`;
}

/**
 * 生成新画布的初始内容：开始与结束直接相连。
 *
 * Returns:
 *     含 nodes 与 edges 的对象。
 */
export function buildInitialFlow() {
  const nodes = [
    { id: "start", type: "start", position: { x: 0, y: 200 }, data: {}, deletable: false },
    { id: "end", type: "end", position: { x: LAYOUT_GAP, y: 200 }, data: {}, deletable: false },
  ];
  const edges = [{ id: "e-start-end", source: "start", target: "end" }];
  return { nodes, edges };
}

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
export function chainOrder(nodes, edges) {
  const fail = (nodeId, message) => ({ order: [], error: { nodeId, message } });
  const byId = new Map(nodes.map((node) => [node.id, node]));
  const starts = nodes.filter((node) => node.type === "start");
  const ends = nodes.filter((node) => node.type === "end");
  if (starts.length !== 1) {
    return fail("", "画布必须恰好有一个开始节点");
  }
  if (ends.length !== 1) {
    return fail("", "画布必须恰好有一个结束节点");
  }
  const outgoing = new Map();
  const incoming = new Map();
  edges.forEach((edge) => {
    if (!byId.has(edge.source) || !byId.has(edge.target)) {
      return;
    }
    if (!outgoing.has(edge.source)) {
      outgoing.set(edge.source, []);
    }
    outgoing.get(edge.source).push(edge.target);
    if (!incoming.has(edge.target)) {
      incoming.set(edge.target, []);
    }
    incoming.get(edge.target).push(edge.source);
  });
  const start = starts[0];
  const end = ends[0];
  if ((incoming.get(start.id) || []).length) {
    return fail(start.id, "不能连线进入开始节点");
  }
  if ((outgoing.get(end.id) || []).length) {
    return fail(end.id, "不能从结束节点连出");
  }
  if ((outgoing.get(start.id) || []).length !== 1) {
    return fail(start.id, "开始节点必须连出一条线");
  }
  if ((incoming.get(end.id) || []).length !== 1) {
    return fail(end.id, "结束节点必须连入一条线");
  }
  for (const node of nodes) {
    if (!isActionType(node.type)) {
      continue;
    }
    if ((incoming.get(node.id) || []).length !== 1) {
      return fail(node.id, "每个动作节点必须有且只有一条入线");
    }
    if ((outgoing.get(node.id) || []).length !== 1) {
      return fail(node.id, "每个动作节点必须有且只有一条出线");
    }
  }
  const order = [];
  const visited = new Set([start.id]);
  let current = start;
  while (current.type !== "end") {
    const nextId = outgoing.get(current.id)[0];
    if (visited.has(nextId)) {
      return fail(nextId, "画布中存在环");
    }
    visited.add(nextId);
    current = byId.get(nextId);
    if (current.type !== "end") {
      order.push(current);
    }
  }
  if (visited.size !== nodes.length) {
    const orphan = nodes.find((node) => !visited.has(node.id));
    return fail(orphan.id, "存在未连入主链的节点");
  }
  return { order, error: null };
}

/**
 * 判断一条连线是否允许（单链规则）。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *     connection: 待建立的连线，含 source 与 target。
 *
 * Returns:
 *     ok 为是否允许，reason 为被拒绝时的提示。
 */
export function canConnect(nodes, edges, connection) {
  const { source, target } = connection;
  const reject = (reason) => ({ ok: false, reason });
  if (!source || !target) {
    return reject("连线不完整");
  }
  if (source === target) {
    return reject("不能连到自己");
  }
  const byId = new Map(nodes.map((node) => [node.id, node]));
  const sourceNode = byId.get(source);
  const targetNode = byId.get(target);
  if (!sourceNode || !targetNode) {
    return reject("节点不存在");
  }
  if (sourceNode.type === "end") {
    return reject("结束节点不能连出");
  }
  if (targetNode.type === "start") {
    return reject("开始节点不能连入");
  }
  const live = edges.filter((edge) => edge.source && edge.target);
  if (live.some((edge) => edge.source === source && edge.target === target)) {
    return reject("这两个节点已经连过");
  }
  if (live.some((edge) => edge.target === target)) {
    return reject("目标节点已有一条入线，每个节点只能有一条入线");
  }
  if (live.some((edge) => edge.source === source)) {
    return reject("来源节点已有一条出线，每个节点只能有一条出线");
  }
  return { ok: true, reason: "" };
}

/**
 * 把一条合法连线加到连线列表开头。
 *
 * Args:
 *     edges: 画布连线列表。
 *     connection: 含 source 与 target 的连线。
 *
 * Returns:
 *     新的连线列表。
 */
export function applyConnection(edges, connection) {
  const { source, target } = connection;
  return [{ id: `e-${source}-${target}`, source, target }, ...edges];
}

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
 *     含 nodes 与 edges 的新对象；结束节点必要时右移，始终排在新节点右侧。
 */
export function insertNodeAtEnd(nodes, edges, type, position) {
  const { order } = chainOrder(nodes, edges);
  const lastId = order.length ? order[order.length - 1].id : "start";
  const node = { id: nextNodeId(), type, position, data: createNodeData(type) };
  const rest = edges.filter(
    (edge) => !(edge.source === lastId && edge.target === "end")
  );
  // 结束节点始终排在新节点右侧，避免两者重叠。
  const endX = Math.max(
    nodes.find((item) => item.type === "end")?.position?.x ?? 0,
    position.x + LAYOUT_GAP
  );
  return {
    nodes: [
      ...nodes.map((item) =>
        item.type === "end"
          ? { ...item, position: { ...item.position, x: endX } }
          : item
      ),
      node,
    ],
    edges: [
      ...rest,
      { id: `e-${lastId}-${node.id}`, source: lastId, target: node.id },
      { id: `e-${node.id}-end`, source: node.id, target: "end" },
    ],
  };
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
 *     含 nodes 与 edges 的新对象；起止节点不会被删除。
 */
export function removeNode(nodes, edges, nodeId) {
  const target = nodes.find((node) => node.id === nodeId);
  if (!target || !isActionType(target.type)) {
    return { nodes, edges };
  }
  const incoming = edges.find((edge) => edge.target === nodeId);
  const outgoing = edges.find((edge) => edge.source === nodeId);
  const rest = edges.filter(
    (edge) => edge.source !== nodeId && edge.target !== nodeId
  );
  const bridge =
    incoming && outgoing
      ? [
          {
            id: `e-${incoming.source}-${outgoing.target}`,
            source: incoming.source,
            target: outgoing.target,
          },
        ]
      : [];
  return { nodes: nodes.filter((node) => node.id !== nodeId), edges: [...rest, ...bridge] };
}

/**
 * 应用一次删除操作：被单独选中的连线直接移除；被删除的节点连同与它相连的连线交给
 * removeNode，由它把前驱接到后继。
 *
 * React Flow 会把被删节点的连带连线一并放进 deletion.edges，不能先把它们滤掉，
 * 否则 removeNode 找不到入边与出边，链路会被斩断。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *     deletion: React Flow 的 onBeforeDelete 入参，含 nodes 与 edges。
 *
 * Returns:
 *     含 nodes 与 edges 的新对象。
 */
export function applyDeletion(nodes, edges, deletion) {
  const deletedIds = new Set((deletion?.nodes || []).map((node) => node.id));
  let nextNodes = nodes;
  let nextEdges = edges.filter(
    (edge) =>
      !(deletion?.edges || []).some((deleted) => deleted.id === edge.id) ||
      deletedIds.has(edge.source) ||
      deletedIds.has(edge.target)
  );
  (deletion?.nodes || []).forEach((node) => {
    const next = removeNode(nextNodes, nextEdges, node.id);
    nextNodes = next.nodes;
    nextEdges = next.edges;
  });
  return { nodes: nextNodes, edges: nextEdges };
}

/**
 * 按链路顺序从左到右重新排布节点；不在链上的节点保持原位。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *
 * Returns:
 *     重新排布后的节点列表。
 */
export function autoLayout(nodes, edges) {
  const { order } = chainOrder(nodes, edges);
  const xOf = new Map([["start", 0]]);
  order.forEach((node, index) => xOf.set(node.id, (index + 1) * LAYOUT_GAP));
  xOf.set("end", (order.length + 1) * LAYOUT_GAP);
  return nodes.map((node) =>
    xOf.has(node.id) ? { ...node, position: { x: xOf.get(node.id), y: 200 } } : node
  );
}

/**
 * 给链上的动作节点写入执行序号（data.seq），不在链上的清空。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *
 * Returns:
 *     新的节点列表；没有任何变化时返回原数组。
 */
export function applySeq(nodes, edges) {
  const { order, error } = chainOrder(nodes, edges);
  const seqOf = new Map();
  if (!error) {
    order.forEach((node, index) => seqOf.set(node.id, index + 1));
  }
  let changed = false;
  const next = nodes.map((node) => {
    if (!isActionType(node.type)) {
      return node;
    }
    const seq = seqOf.get(node.id) || null;
    if ((node.data?.seq ?? null) === seq) {
      return node;
    }
    changed = true;
    return { ...node, data: { ...(node.data || {}), seq } };
  });
  return changed ? next : nodes;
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
  const cleanData = (data = {}) => {
    const cleaned = {};
    Object.entries(data).forEach(([key, value]) => {
      if (key === "seq" || value === undefined) {
        return;
      }
      cleaned[key] = value;
    });
    return cleaned;
  };
  return {
    format: CANVAS_FORMAT,
    device_id: deviceId,
    nodes: nodes.map((node) => ({
      id: node.id,
      type: node.type,
      position: {
        x: Math.round(node.position?.x || 0),
        y: Math.round(node.position?.y || 0),
      },
      ...(isActionType(node.type) ? { data: cleanData(node.data) } : {}),
    })),
    edges: edges.map((edge, index) => ({
      id: edge.id || `e${index}`,
      source: edge.source,
      target: edge.target,
    })),
  };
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
  const nodes = (graph?.nodes || []).map((node) => {
    const terminal = !isActionType(node.type);
    return {
      id: node.id,
      type: node.type,
      position: { x: node.position?.x || 0, y: node.position?.y || 0 },
      data: terminal ? {} : { ...createNodeData(node.type), ...(node.data || {}) },
      deletable: terminal ? false : undefined,
    };
  });
  const edges = (graph?.edges || []).map((edge, index) => ({
    id: edge.id || `e${index}`,
    source: edge.source,
    target: edge.target,
  }));
  return { nodes, edges };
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
      position: { x: (index + 1) * LAYOUT_GAP, y: 200 },
      data: stepToNodeData(step),
    });
    edges.push({ id: `e-${previousId}-${id}`, source: previousId, target: id });
    previousId = id;
  });
  nodes.push({
    id: "end",
    type: "end",
    position: { x: (steps.length + 1) * LAYOUT_GAP, y: 200 },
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

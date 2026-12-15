/** 自动布局时相邻节点的水平间距（像素）。 */
export const LAYOUT_GAP = 340;

/** 自动布局时节点所在的纵坐标（像素）。 */
export const LAYOUT_Y = 200;

/** 从节点库拖拽时写入 dataTransfer 的类型标识。 */
export const NODE_MIME = "application/speclabos-canvas-node";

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
  return {
    nodes: [
      { id: "start", type: "start", position: { x: 0, y: LAYOUT_Y }, data: {}, deletable: false },
      { id: "end", type: "end", position: { x: LAYOUT_GAP, y: LAYOUT_Y }, data: {}, deletable: false },
    ],
    edges: [{ id: "e-start-end", source: "start", target: "end" }],
  };
}

/**
 * 计算从开始到结束的单链上的动作节点顺序。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *     isActionType: 判断节点类型是否为动作节点。
 *
 * Returns:
 *     order 为按执行顺序排列的动作节点；不满足单链时 order 为空数组，error 含 nodeId 与 message。
 */
export function chainOrder(nodes, edges, isActionType) {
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
 * 把一个现成的节点接到链路末尾（结束节点之前）。
 *
 * 链路不完整时退回接到开始节点，和重构前的行为一致。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *     node: 新节点，含 id、type、position、data。
 *     isActionType: 判断节点类型是否为动作节点。
 *
 * Returns:
 *     含 nodes 与 edges 的新对象；结束节点必要时右移，始终排在新节点右侧。
 */
export function insertNodeAtEnd(nodes, edges, node, isActionType) {
  const { order } = chainOrder(nodes, edges, isActionType);
  const lastId = order.length ? order[order.length - 1].id : "start";
  const rest = edges.filter(
    (edge) => !(edge.source === lastId && edge.target === "end")
  );
  // 结束节点始终排在新节点右侧，避免两者重叠。
  const endX = Math.max(
    nodes.find((item) => item.type === "end")?.position?.x ?? 0,
    node.position.x + LAYOUT_GAP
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
 *     isActionType: 判断节点类型是否为动作节点。
 *
 * Returns:
 *     含 nodes 与 edges 的新对象；起止节点不会被删除。
 */
export function removeNode(nodes, edges, nodeId, isActionType) {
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
 *     isActionType: 判断节点类型是否为动作节点。
 *
 * Returns:
 *     含 nodes 与 edges 的新对象。
 */
export function applyDeletion(nodes, edges, deletion, isActionType) {
  const deletedIds = new Set((deletion?.nodes || []).map((node) => node.id));
  let nextNodes = nodes;
  let nextEdges = edges.filter(
    (edge) =>
      !(deletion?.edges || []).some((deleted) => deleted.id === edge.id) ||
      deletedIds.has(edge.source) ||
      deletedIds.has(edge.target)
  );
  (deletion?.nodes || []).forEach((node) => {
    const next = removeNode(nextNodes, nextEdges, node.id, isActionType);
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
 *     isActionType: 判断节点类型是否为动作节点。
 *
 * Returns:
 *     重新排布后的节点列表。
 */
export function autoLayout(nodes, edges, isActionType) {
  const { order } = chainOrder(nodes, edges, isActionType);
  const xOf = new Map([["start", 0]]);
  order.forEach((node, index) => xOf.set(node.id, (index + 1) * LAYOUT_GAP));
  xOf.set("end", (order.length + 1) * LAYOUT_GAP);
  return nodes.map((node) =>
    xOf.has(node.id) ? { ...node, position: { x: xOf.get(node.id), y: LAYOUT_Y } } : node
  );
}

/**
 * 给链上的动作节点写入执行序号（data.seq），不在链上的清空。
 *
 * Args:
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *     isActionType: 判断节点类型是否为动作节点。
 *
 * Returns:
 *     新的节点列表；没有任何变化时返回原数组。
 */
export function applySeq(nodes, edges, isActionType) {
  const { order, error } = chainOrder(nodes, edges, isActionType);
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
 *     format: 画布格式标识，如 sa-canvas/v1。
 *     deviceField: 设备标识在画布 JSON 里的字段名。
 *     deviceId: 设备标识。
 *     nodes: 画布节点列表。
 *     edges: 画布连线列表。
 *     isActionType: 判断节点类型是否为动作节点。
 *
 * Returns:
 *     符合格式约定的画布 JSON。
 */
export function serializeGraph({ format, deviceField, deviceId, nodes, edges, isActionType }) {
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
    format,
    [deviceField]: deviceId,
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
 * 把保存的画布 JSON 还原成运行时状态。
 *
 * Args:
 *     graph: 画布 JSON。
 *     options.isActionType: 判断节点类型是否为动作节点。
 *     options.prepareData: 整理节点 data 的函数，入参是节点类型与保存的 data。
 *
 * Returns:
 *     含 nodes 与 edges 的对象。
 */
export function graphToFlow(graph, { isActionType, prepareData } = {}) {
  const nodes = (graph?.nodes || []).map((node) => {
    const action = isActionType ? isActionType(node.type) : true;
    const data = node.data || {};
    return {
      id: node.id,
      type: node.type,
      position: { x: node.position?.x || 0, y: node.position?.y || 0 },
      data: action && prepareData ? prepareData(node.type, data) : action ? { ...data } : {},
      deletable: action ? undefined : false,
    };
  });
  const edges = (graph?.edges || []).map((edge, index) => ({
    id: edge.id || `e${index}`,
    source: edge.source,
    target: edge.target,
  }));
  return { nodes, edges };
}

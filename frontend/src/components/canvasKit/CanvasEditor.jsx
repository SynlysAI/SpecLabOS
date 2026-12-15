import React, {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useMemo,
  useRef,
  useState,
} from "react";
import { message } from "antd";
import {
  Background,
  Controls,
  MarkerType,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  useReactFlow,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { CanvasActionsContext } from "./canvasContext";
import { LAYOUT_GAP, LAYOUT_Y, NODE_MIME } from "./graphRules";
import "./canvas-kit.css";

/** 连线：平滑曲线加流动虚线和箭头。 */
const DEFAULT_EDGE_OPTIONS = {
  animated: true,
  markerEnd: { type: MarkerType.ArrowClosed, color: "#a9b4c4", width: 18, height: 18 },
};

/**
 * 解析拖入画布的节点库数据：JSON 里带 type 与 data，否则整段文本就是节点类型。
 *
 * Args:
 *     raw: dataTransfer 里的文本。
 *
 * Returns:
 *     含 type 与 data 的对象。
 */
function parseDragPayload(raw) {
  if (raw && raw.startsWith("{")) {
    try {
      const parsed = JSON.parse(raw);
      return { type: parsed.type, data: parsed.data };
    } catch (error) {
      return { type: "", data: undefined };
    }
  }
  return { type: raw, data: undefined };
}

const CanvasEditorInner = forwardRef(function CanvasEditorInner(
  {
    nodeTypes,
    nodeMeta,
    model,
    initialGraph,
    readOnly,
    contextValue,
    issues,
    onChange,
    onNodeContextMenu,
    onNodeDoubleClick,
    onPaneClick,
    mimeType = NODE_MIME,
  },
  ref
) {
  const initial = useMemo(
    () => (initialGraph ? model.graphToFlow(initialGraph) : model.buildInitialFlow()),
    [initialGraph, model]
  );
  const [nodes, setNodes, onNodesChange] = useNodesState(initial.nodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState(initial.edges);
  const { screenToFlowPosition, fitView } = useReactFlow();
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;

  useEffect(() => {
    setNodes((current) => model.applySeq(current, edges));
    onChangeRef.current?.(model.serialize(nodes, edges));
  }, [nodes, edges, model, setNodes]);

  /**
   * 各节点独立维护展开态，支持同时展开多个节点：
   * 拖动节点不会触发 onNodeClick（不展开），点击画布空白处或点击其它节点都不会收起已展开节点，
   * 只有再次点击该节点头部或删除该节点时才会收起。
   */
  const [expandedIds, setExpandedIds] = useState(() => new Set());

  /** 切换单个节点的展开/收起态。 */
  const toggleExpand = useCallback((nodeId) => {
    setExpandedIds((current) => {
      const next = new Set(current);
      if (next.has(nodeId)) {
        next.delete(nodeId);
      } else {
        next.add(nodeId);
      }
      return next;
    });
  }, []);

  /** 点击节点卡片：独立切换该节点的展开/收起状态；起止节点不参与展开。 */
  const onNodeClick = useCallback(
    (_event, node) => {
      if (nodeMeta?.[node.type]?.kind === "terminal") {
        return;
      }
      toggleExpand(node.id);
    },
    [nodeMeta, toggleExpand]
  );

  /**
   * 在指定位置添加节点；未指定位置时新节点落在结束节点原来的位置。
   *
   * Args:
   *     type: 节点类型。
   *     position: 坐标，可为空。
   *     data: 节点库预置的节点数据，可为空。
   */
  const addNode = useCallback(
    (type, position, data) => {
      if (!model.isActionType(type)) {
        return;
      }
      const endNode = nodes.find((node) => node.type === "end");
      const spot = position || {
        x: endNode?.position?.x ?? LAYOUT_GAP,
        y: endNode?.position?.y ?? LAYOUT_Y,
      };
      const next = model.insertNode(nodes, edges, type, spot, data);
      setNodes(next.nodes);
      setEdges(next.edges);
    },
    [nodes, edges, model, setNodes, setEdges]
  );

  /**
   * 更新一个节点的数据。
   *
   * Args:
   *     nodeId: 节点 ID。
   *     patch: 数据补丁。
   */
  const updateNodeData = useCallback(
    (nodeId, patch) => {
      setNodes((current) =>
        current.map((node) =>
          node.id === nodeId ? { ...node, data: { ...(node.data || {}), ...patch } } : node
        )
      );
    },
    [setNodes]
  );

  /**
   * 删除一个动作节点并接回前后节点。
   *
   * Args:
   *     nodeId: 节点 ID。
   */
  const removeNodeById = useCallback(
    (nodeId) => {
      const next = model.removeNode(nodes, edges, nodeId);
      setNodes(next.nodes);
      setEdges(next.edges);
      setExpandedIds((current) => {
        if (!current.has(nodeId)) {
          return current;
        }
        const updated = new Set(current);
        updated.delete(nodeId);
        return updated;
      });
    },
    [nodes, edges, model, setNodes, setEdges]
  );

  /**
   * 建立一条连线；不满足单链规则时给出提示，并且不加边。
   *
   * 不设置 isValidConnection：React Flow 只在连线有效时才触发 onConnect，
   * 设了它这里的拒绝提示就永远走不到。拒绝的连线由本函数校验并丢弃。
   *
   * Args:
   *     connection: 含 source 与 target 的连线。
   */
  const onConnect = useCallback(
    (connection) => {
      const verdict = model.canConnect(nodes, edges, connection);
      if (!verdict.ok) {
        message.info(verdict.reason);
        return;
      }
      setEdges((current) => model.applyConnection(current, connection));
    },
    [nodes, edges, model, setEdges]
  );

  /**
   * 接管删除键：删连线只移除该连线；删节点走自动接回逻辑。
   *
   * Args:
   *     deletion: React Flow 传来的待删除节点与连线。
   *
   * Returns:
   *     固定返回 false，阻止 React Flow 的默认删除。
   */
  const onBeforeDelete = useCallback(
    (deletion) => {
      const next = model.applyDeletion(nodes, edges, deletion);
      const deletedIds = new Set((deletion?.nodes || []).map((node) => node.id));
      setNodes(next.nodes);
      setEdges(next.edges);
      if (deletedIds.size > 0) {
        setExpandedIds((current) => {
          let changed = false;
          const updated = new Set(current);
          deletedIds.forEach((id) => {
            if (updated.delete(id)) {
              changed = true;
            }
          });
          return changed ? updated : current;
        });
      }
      return false;
    },
    [nodes, edges, model, setNodes, setEdges]
  );

  /**
   * 从节点库拖入画布时在落点添加节点。
   *
   * Args:
   *     event: 拖放事件。
   */
  const onDrop = useCallback(
    (event) => {
      event.preventDefault();
      const payload = parseDragPayload(event.dataTransfer.getData(mimeType));
      if (readOnly || !model.isActionType(payload.type)) {
        return;
      }
      addNode(
        payload.type,
        screenToFlowPosition({ x: event.clientX, y: event.clientY }),
        payload.data
      );
    },
    [addNode, mimeType, model, readOnly, screenToFlowPosition]
  );

  /** 链上排在指定节点之前的动作节点，供表单里的参数引用使用。 */
  const getPreviousNodes = useCallback(
    (nodeId) => {
      const { order } = model.chainOrder(nodes, edges);
      const index = order.findIndex((node) => node.id === nodeId);
      return index > 0 ? order.slice(0, index) : [];
    },
    [nodes, edges, model]
  );

  /** 链上全部按执行顺序排列的动作节点，供父图节点感知上下游关系。 */
  const getOrderedNodes = useCallback(
    () => model.chainOrder(nodes, edges).order,
    [nodes, edges, model]
  );

  useImperativeHandle(
    ref,
    () => ({
      addNode,
      updateNodeData,
      removeNode: removeNodeById,
      toggleExpand,
      autoLayout: () => setNodes((current) => model.autoLayout(current, edges)),
      // 适配画布时最多放大到原始比例，避免短链路被放得过大
      fitView: (options) => fitView({ maxZoom: 1, ...(options || {}) }),
      // 整图替换：Agent 编排生成结果直接铺到画布上，等节点渲染完再适配画布
      loadGraph: (graph) => {
        const flow = model.graphToFlow(graph);
        setExpandedIds(new Set());
        setNodes(flow.nodes);
        setEdges(flow.edges);
        setTimeout(() => fitView({ padding: 0.25, duration: 300, maxZoom: 1 }), 80);
      },
      focusNode: (nodeId) => {
        setExpandedIds((current) => {
          if (current.has(nodeId)) {
            return current;
          }
          const updated = new Set(current);
          updated.add(nodeId);
          return updated;
        });
        fitView({ nodes: [{ id: nodeId }], duration: 400, maxZoom: 1 });
      },
    }),
    [addNode, updateNodeData, removeNodeById, toggleExpand, edges, fitView, model, setNodes, setEdges]
  );

  const actions = useMemo(
    () => ({
      updateNodeData,
      removeNode: removeNodeById,
      toggleExpand,
      issues: issues || [],
      readOnly: Boolean(readOnly),
      expandedNodeIds: expandedIds,
      getPreviousNodes,
      getOrderedNodes,
      // 节点登记项默认直接取自 nodeMeta 入参，各画布不必再经 contextValue 重复提供
      getNodeMeta: (type) => nodeMeta?.[type],
      ...(contextValue || {}),
    }),
    [
      updateNodeData,
      removeNodeById,
      toggleExpand,
      issues,
      readOnly,
      expandedIds,
      getPreviousNodes,
      getOrderedNodes,
      nodeMeta,
      contextValue,
    ]
  );

  return (
    <CanvasActionsContext.Provider value={actions}>
      <div className="sa-canvas-flow">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          onNodesChange={onNodesChange}
          onEdgesChange={onEdgesChange}
          nodeTypes={nodeTypes}
          defaultEdgeOptions={DEFAULT_EDGE_OPTIONS}
          onConnect={onConnect}
          onNodeClick={onNodeClick}
          onNodeContextMenu={onNodeContextMenu}
          onNodeDoubleClick={onNodeDoubleClick}
          onPaneClick={onPaneClick}
          connectionRadius={30}
          onBeforeDelete={onBeforeDelete}
          onDrop={onDrop}
          onDragOver={(event) => {
            event.preventDefault();
            event.dataTransfer.dropEffect = "move";
          }}
          fitView
          fitViewOptions={{ padding: 0.25, maxZoom: 1 }}
          minZoom={0.35}
          maxZoom={1.6}
          nodesDraggable={!readOnly}
          nodesConnectable={!readOnly}
          elementsSelectable
          deleteKeyCode={readOnly ? null : ["Backspace", "Delete"]}
        >
          <Background variant="dots" gap={22} size={1.6} color="#c4ccd8" />
          <Controls showInteractive={false} />
          <MiniMap
            nodeColor={(node) => nodeMeta?.[node.type]?.color || "#94a3b8"}
            nodeStrokeRadius={3}
            maskColor="rgb(244, 246, 248, 0.72)"
          />
        </ReactFlow>
      </div>
    </CanvasActionsContext.Provider>
  );
});

/**
 * 通用画布编辑器：图规则、节点登记项与节点间共享的信息由外部传入。
 *
 * Args:
 *     props.nodeTypes: 节点类型到渲染组件的映射。
 *     props.nodeMeta: 节点登记项，键是节点类型。
 *     props.model: 图规则函数集合。
 *     props.initialGraph: 打开时还原的画布 JSON；为空时新建一张空画布。
 *     props.readOnly: 只读时为 true。
 *     props.contextValue: 节点表单可以读到的附加信息。
 *     props.issues: 校验问题列表。
 *     props.onChange: 画布内容变化回调，参数是序列化后的画布 JSON。
 *     props.mimeType: 拖拽时写入 dataTransfer 的类型标识。
 *     ref: 命令句柄，提供 addNode、autoLayout、fitView、focusNode。
 *
 * Returns:
 *     画布编辑器元素。
 */
const CanvasEditor = forwardRef(function CanvasEditor(props, ref) {
  return (
    <ReactFlowProvider>
      <CanvasEditorInner {...props} ref={ref} />
    </ReactFlowProvider>
  );
});

export default CanvasEditor;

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
import StepNode from "./StepNode";
import { CanvasActionsContext } from "./canvasContext";
import {
  LAYOUT_GAP,
  NODE_MIME,
  applyConnection,
  applyDeletion,
  applySeq,
  autoLayout,
  buildInitialFlow,
  canConnect,
  graphToFlow,
  insertNodeAtEnd,
  removeNode,
  serializeGraph,
} from "./canvasModel";
import { NODE_META, isActionType } from "./nodeLibrary";

const NODE_TYPES = Object.fromEntries(
  [
    "start",
    "end",
    "click",
    "double_click",
    "type",
    "hotkey",
    "press_enter",
    "ocr",
    "wait",
  ].map((type) => [type, StepNode])
);

/** 连线：平滑曲线加流动虚线和箭头（与参考画板一致）。 */
const DEFAULT_EDGE_OPTIONS = {
  animated: true,
  markerEnd: { type: MarkerType.ArrowClosed, color: "#a9b4c4", width: 18, height: 18 },
};

/**
 * 小地图里的节点颜色：起止用强调色，动作取所属分组的颜色。
 *
 * Args:
 *     node: 画布节点。
 *
 * Returns:
 *     颜色值。
 */
function minimapNodeColor(node) {
  return NODE_META[node.type]?.color || "#94a3b8";
}

const CanvasEditorInner = forwardRef(function CanvasEditorInner(
  { deviceId, initialGraph, readOnly, anchors, viewImages, issues, onChange },
  ref
) {
  const initial = useMemo(
    () => (initialGraph ? graphToFlow(initialGraph) : buildInitialFlow()),
    [initialGraph]
  );
  const [nodes, setNodes, onNodesChange] = useNodesState(initial.nodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState(initial.edges);
  const { screenToFlowPosition, fitView } = useReactFlow();
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;

  useEffect(() => {
    setNodes((current) => applySeq(current, edges));
    onChangeRef.current?.(serializeGraph(deviceId, nodes, edges));
  }, [nodes, edges, deviceId, setNodes]);

  /**
   * 同一时刻只展开一个节点（展开即选中）。React Flow 在按下和开始拖动时也会自己改选中态，
   * 这里始终以展开态为准，所以拖动不会展开节点，只有点击卡片才会切换。
   */
  const [expandedId, setExpandedId] = useState(null);
  useEffect(() => {
    setNodes((current) => {
      let changed = false;
      const next = current.map((node) => {
        const want = node.id === expandedId;
        if (Boolean(node.selected) !== want) {
          changed = true;
          return { ...node, selected: want };
        }
        return node;
      });
      return changed ? next : current;
    });
  }, [nodes, expandedId, setNodes]);

  /** 点击节点卡片：未展开则展开，已展开则收起。 */
  const onNodeClick = useCallback((_event, node) => {
    setExpandedId((current) => (current === node.id ? null : node.id));
  }, []);

  /** 点击画布空白：收起当前展开的节点。 */
  const onPaneClick = useCallback(() => setExpandedId(null), []);

  /**
   * 在指定位置添加节点；未指定位置时新节点落在结束节点原来的位置，
   * 结束节点右移（由 insertNodeAtEnd 完成）。
   *
   * Args:
   *     type: 动作类型。
   *     position: 坐标，可为空。
   */
  const addNode = useCallback(
    (type, position) => {
      if (!isActionType(type)) {
        return;
      }
      const endNode = nodes.find((node) => node.type === "end");
      const spot = position || {
        x: endNode?.position?.x ?? LAYOUT_GAP,
        y: endNode?.position?.y ?? 200,
      };
      const next = insertNodeAtEnd(nodes, edges, type, spot);
      setNodes(next.nodes);
      setEdges(next.edges);
    },
    [nodes, edges, setNodes, setEdges]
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
      const next = removeNode(nodes, edges, nodeId);
      setNodes(next.nodes);
      setEdges(next.edges);
    },
    [nodes, edges, setNodes, setEdges]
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
      const verdict = canConnect(nodes, edges, connection);
      if (!verdict.ok) {
        message.info(verdict.reason);
        return;
      }
      setEdges((current) => applyConnection(current, connection));
    },
    [nodes, edges, setEdges]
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
      const next = applyDeletion(nodes, edges, deletion);
      setNodes(next.nodes);
      setEdges(next.edges);
      return false;
    },
    [nodes, edges, setNodes, setEdges]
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
      const type = event.dataTransfer.getData(NODE_MIME);
      if (readOnly || !isActionType(type)) {
        return;
      }
      addNode(type, screenToFlowPosition({ x: event.clientX, y: event.clientY }));
    },
    [addNode, readOnly, screenToFlowPosition]
  );

  useImperativeHandle(
    ref,
    () => ({
      addNode,
      autoLayout: () => setNodes((current) => autoLayout(current, edges)),
      fitView: (options) => fitView(options),
      focusNode: (nodeId) => {
        setExpandedId(nodeId);
        fitView({ nodes: [{ id: nodeId }], duration: 400, maxZoom: 1 });
      },
    }),
    [addNode, edges, fitView, setNodes]
  );

  const contextValue = useMemo(
    () => ({
      updateNodeData,
      removeNode: removeNodeById,
      issues: issues || [],
      readOnly: Boolean(readOnly),
      anchors: anchors || null,
      viewImages: viewImages || {},
    }),
    [updateNodeData, removeNodeById, issues, readOnly, anchors, viewImages]
  );

  return (
    <CanvasActionsContext.Provider value={contextValue}>
      <div className="sa-canvas-flow">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          onNodesChange={onNodesChange}
          onEdgesChange={onEdgesChange}
          nodeTypes={NODE_TYPES}
          defaultEdgeOptions={DEFAULT_EDGE_OPTIONS}
          onConnect={onConnect}
          onNodeClick={onNodeClick}
          onPaneClick={onPaneClick}
          connectionRadius={30}
          onBeforeDelete={onBeforeDelete}
          onDrop={onDrop}
          onDragOver={(event) => {
            event.preventDefault();
            event.dataTransfer.dropEffect = "move";
          }}
          fitView
          fitViewOptions={{ padding: 0.25 }}
          minZoom={0.35}
          maxZoom={1.6}
          nodesDraggable={!readOnly}
          nodesConnectable={!readOnly}
          elementsSelectable
          deleteKeyCode={readOnly ? null : ["Backspace", "Delete"]}
        >
          <Background variant="dots" gap={22} size={1.6} color="#c4ccd8" />
          <Controls showInteractive={false} />
          <MiniMap nodeColor={minimapNodeColor} nodeStrokeRadius={3} maskColor="rgb(244, 246, 248, 0.72)" />
        </ReactFlow>
      </div>
    </CanvasActionsContext.Provider>
  );
});

const CanvasEditor = forwardRef(function CanvasEditor(props, ref) {
  return (
    <ReactFlowProvider>
      <CanvasEditorInner {...props} ref={ref} />
    </ReactFlowProvider>
  );
});

export default CanvasEditor;

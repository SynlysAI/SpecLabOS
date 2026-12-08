import React, { forwardRef, useCallback, useEffect, useImperativeHandle, useMemo, useRef } from "react";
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
  applySeq,
  autoLayout,
  buildInitialFlow,
  canConnect,
  chainOrder,
  graphToFlow,
  insertNodeAtEnd,
  removeNode,
  serializeGraph,
} from "./canvasModel";
import { isActionType } from "./nodeLibrary";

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

const DEFAULT_EDGE_OPTIONS = {
  type: "smoothstep",
  animated: true,
  markerEnd: { type: MarkerType.ArrowClosed },
};

const CanvasEditorInner = forwardRef(function CanvasEditorInner(
  { deviceId, initialGraph, readOnly, anchors, issues, onChange },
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
   * 在指定位置添加节点；未指定位置时放到链路末尾。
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
      const { order } = chainOrder(nodes, edges);
      const spot = position || { x: (order.length + 1) * LAYOUT_GAP, y: 200 };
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
   * 建立一条连线；不满足单链规则时给出提示。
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

  const isValidConnection = useCallback(
    (connection) => canConnect(nodes, edges, connection).ok,
    [nodes, edges]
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
    ({ nodes: deletedNodes, edges: deletedEdges }) => {
      let nextNodes = nodes;
      let nextEdges = edges.filter(
        (edge) => !deletedEdges.some((deleted) => deleted.id === edge.id)
      );
      deletedNodes.forEach((node) => {
        const next = removeNode(nextNodes, nextEdges, node.id);
        nextNodes = next.nodes;
        nextEdges = next.edges;
      });
      setNodes(nextNodes);
      setEdges(nextEdges);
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
        setNodes((current) =>
          current.map((node) => ({ ...node, selected: node.id === nodeId }))
        );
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
    }),
    [updateNodeData, removeNodeById, issues, readOnly, anchors]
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
          isValidConnection={isValidConnection}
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
          <Background gap={22} />
          <Controls showInteractive={false} />
          <MiniMap pannable zoomable />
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

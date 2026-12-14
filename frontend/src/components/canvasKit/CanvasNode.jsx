import React from "react";
import { Handle, Position } from "@xyflow/react";
import { CloseOutlined } from "@ant-design/icons";
import NodeIcon from "./icons";
import { useCanvasActions } from "./canvasContext";
import "./canvas-kit.css";

const DEFAULT_META = { label: "", kind: "action", color: "#0d4f8c" };

/**
 * 通用节点卡片：起止节点显示为胶囊；动作节点未展开时显示标题与参数摘要，展开后显示登记的参数表单。
 * 卡片的强调色（头部浅色底、连接点描边、选中描边）取自节点登记项的 color。
 *
 * React Flow 会传入 id、type、data、selected。
 *
 * Returns:
 *     节点卡片元素。
 */
export default function CanvasNode({ id, type, data, selected }) {
  const actions = useCanvasActions() || {};
  const meta = (actions.getNodeMeta && actions.getNodeMeta(type)) || {
    ...DEFAULT_META,
    label: type,
  };
  const readOnly = Boolean(actions.readOnly);
  const color = meta.color || DEFAULT_META.color;

  if (meta.kind === "terminal") {
    return (
      <div
        className={`sa-canvas-terminal${selected ? " is-selected" : ""}`}
        style={{ "--node-color": color }}
      >
        {type === "end" && (
          <Handle type="target" position={Position.Left} className="sa-canvas-handle" />
        )}
        <NodeIcon name={meta.icon} size={12} />
        <span>{meta.label}</span>
        {type === "start" && (
          <Handle type="source" position={Position.Right} className="sa-canvas-handle" />
        )}
      </div>
    );
  }

  const expanded = actions.expandedNodeIds
    ? actions.expandedNodeIds.has(id)
    : Boolean(selected);
  const runState = actions.nodeRunStates?.[id] || "";
  const nodeIssues = (actions.issues || []).filter((issue) => issue.node_id === id);
  const { title, detail } = meta.summarize
    ? meta.summarize(data, type, id, actions)
    : { title: meta.label, detail: "" };
  const className = [
    "sa-canvas-node",
    expanded || selected ? "is-selected" : "",
    expanded && meta.FormComponent ? "is-expanded" : "",
    nodeIssues.length ? "has-error" : "",
    runState ? `is-run-${runState}` : "",
  ]
    .filter(Boolean)
    .join(" ");
  const nodeStyle = {
    "--node-color": color,
    ...(meta.expandedWidth ? { "--node-expanded-width": `${meta.expandedWidth}px` } : {}),
  };

  return (
    <div className={className} style={nodeStyle}>
      <Handle type="target" position={Position.Left} className="sa-canvas-handle" />
      <div className="sa-canvas-node__header">
        <span className="sa-canvas-node__icon">
          <NodeIcon name={meta.icon} size={14} />
        </span>
        <span className="sa-canvas-node__texts">
          <span className="sa-canvas-node__title" title={title}>
            {title}
          </span>
          <span className="sa-canvas-node__summary" title={detail}>
            {detail}
          </span>
        </span>
        {data.seq || meta.showId ? (
          <span
            className="sa-canvas-node__seq"
            title={meta.showId && !data.seq ? `步骤 ID：${id}` : ""}
          >
            {data.seq || id}
          </span>
        ) : null}
        {!readOnly && (
          <button
            type="button"
            className="nodrag sa-canvas-node__close"
            aria-label="删除节点"
            title="删除节点"
            onClick={(event) => {
              event.stopPropagation();
              actions.removeNode(id);
            }}
          >
            <CloseOutlined />
          </button>
        )}
      </div>
      {meta.CardBadge ? (
        <div
          className="nodrag sa-canvas-node__badge"
          onClick={(event) => event.stopPropagation()}
        >
          <meta.CardBadge
            id={id}
            type={type}
            data={data}
            disabled={readOnly}
            runState={runState}
          />
        </div>
      ) : null}
      {nodeIssues.map((issue, index) => (
        <div key={`${issue.node_id}-${issue.field}-${index}`} className="sa-canvas-node__issue">
          {issue.message}
        </div>
      ))}
      {expanded && meta.FormComponent ? (
        <div
          className="nodrag nowheel sa-canvas-node__form"
          onClick={(event) => event.stopPropagation()}
        >
          <meta.FormComponent
            id={id}
            type={type}
            data={data}
            disabled={readOnly}
            previousNodes={actions.getPreviousNodes ? actions.getPreviousNodes(id) : []}
            onChange={(patch) => actions.updateNodeData(id, patch)}
          />
        </div>
      ) : null}
      <Handle type="source" position={Position.Right} className="sa-canvas-handle" />
    </div>
  );
}

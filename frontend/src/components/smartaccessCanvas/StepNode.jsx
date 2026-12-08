import React from "react";
import { Handle, Position } from "@xyflow/react";
import { CloseOutlined } from "@ant-design/icons";
import NodeIcon from "./nodeIcons";
import StepNodeForm from "./StepNodeForm";
import { NODE_META, describeNode } from "./nodeLibrary";
import { useCanvasActions } from "./canvasContext";

/**
 * 画布节点卡片：起止节点显示为胶囊；动作节点未展开时显示标题与参数说明，展开后显示表单。
 * 卡片的强调色（头部浅色底、连接点描边、选中描边）取自动作所属的分组。
 *
 * React Flow 会传入 id、type、data、selected。
 *
 * Returns:
 *     节点卡片元素。
 */
export default function StepNode({ id, type, data, selected }) {
  const actions = useCanvasActions() || {};
  const meta = NODE_META[type] || { label: type, kind: "action", color: "#0d4f8c" };
  const readOnly = Boolean(actions.readOnly);
  const color = meta.color || "#0d4f8c";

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

  const nodeIssues = (actions.issues || []).filter((issue) => issue.node_id === id);
  const { title, detail } = describeNode(type, data);
  const className = [
    "sa-canvas-node",
    selected ? "is-selected" : "",
    nodeIssues.length ? "has-error" : "",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <div className={className} style={{ "--node-color": color }}>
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
        {data.seq ? <span className="sa-canvas-node__seq">{data.seq}</span> : null}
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
      {nodeIssues.map((issue) => (
        <div key={`${issue.node_id}-${issue.field}`} className="sa-canvas-node__issue">
          {issue.message}
        </div>
      ))}
      {selected && (
        <div
          className="nodrag nowheel sa-canvas-node__form"
          onClick={(event) => event.stopPropagation()}
        >
          <StepNodeForm
            type={type}
            data={data}
            disabled={readOnly}
            onChange={(patch) => actions.updateNodeData(id, patch)}
          />
        </div>
      )}
      <Handle type="source" position={Position.Right} className="sa-canvas-handle" />
    </div>
  );
}

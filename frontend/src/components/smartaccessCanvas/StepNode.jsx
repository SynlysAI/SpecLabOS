import React from "react";
import { Handle, Position } from "@xyflow/react";
import { CloseOutlined } from "@ant-design/icons";
import StepNodeForm from "./StepNodeForm";
import { NODE_META, summarizeNode } from "./nodeLibrary";
import { useCanvasActions } from "./canvasContext";

/**
 * 画布节点卡片：起止节点显示为胶囊；动作节点未选中显示摘要，选中展开表单。
 *
 * React Flow 会传入 id、type、data、selected。
 *
 * Returns:
 *     节点卡片元素。
 */
export default function StepNode({ id, type, data, selected }) {
  const actions = useCanvasActions() || {};
  const meta = NODE_META[type] || { label: type, kind: "action" };
  const readOnly = Boolean(actions.readOnly);

  if (meta.kind === "terminal") {
    return (
      <div className="sa-canvas-terminal">
        {type === "end" && <Handle type="target" position={Position.Left} />}
        <span>{meta.label}</span>
        {type === "start" && <Handle type="source" position={Position.Right} />}
      </div>
    );
  }

  const nodeIssues = (actions.issues || []).filter((issue) => issue.node_id === id);
  const className = [
    "sa-canvas-node",
    selected ? "is-selected" : "",
    nodeIssues.length ? "has-error" : "",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <div className={className}>
      <Handle type="target" position={Position.Left} className="sa-canvas-handle" />
      <div className="sa-canvas-node__header">
        <span className="sa-canvas-node__badge">{meta.label}</span>
        <span className="sa-canvas-node__summary">{summarizeNode(type, data)}</span>
        {data.seq ? <span className="sa-canvas-node__seq">{data.seq}</span> : null}
        {!readOnly && (
          <button
            type="button"
            className="nodrag sa-canvas-node__close"
            aria-label="删除节点"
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
        <div className="nodrag nowheel sa-canvas-node__form">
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

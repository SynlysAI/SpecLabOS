import React from "react";
import { ACTION_GROUPS, NODE_META } from "./nodeLibrary";

/**
 * 画布左侧的节点库，按动作分组；点击或拖入画布添加。
 *
 * Args:
 *     props.onAdd: 点击添加的回调，参数为动作类型。
 *     props.onDragStart: 开始拖拽的回调，参数为事件与动作类型。
 *
 * Returns:
 *     节点库面板。
 */
export default function NodePalette({ onAdd, onDragStart }) {
  return (
    <aside className="sa-canvas-palette">
      <div className="sa-canvas-palette__title">节点库</div>
      {ACTION_GROUPS.map((group) => (
        <div key={group.key} className="sa-canvas-palette__group">
          <div className="sa-canvas-palette__group-title">{group.label}</div>
          {group.items.map((type) => (
            <div
              key={type}
              className="sa-canvas-palette__item"
              draggable
              onDragStart={(event) => onDragStart(event, type)}
              onClick={() => onAdd(type)}
            >
              <span className="sa-canvas-palette__dot" data-group={group.key} />
              <span>{NODE_META[type].label}</span>
            </div>
          ))}
        </div>
      ))}
      <div className="sa-canvas-palette__hint">
        点击或拖入画布添加，新节点接到链路末尾；每个节点一进一出。
      </div>
    </aside>
  );
}

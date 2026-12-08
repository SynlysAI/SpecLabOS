import React from "react";
import NodeIcon from "./nodeIcons";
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
      <div className="sa-canvas-palette__scroll">
        {ACTION_GROUPS.map((group) => (
          <div
            key={group.key}
            className="sa-canvas-palette__group"
            style={{ "--group-color": group.color }}
          >
            <div className="sa-canvas-palette__group-title">
              <span className="sa-canvas-palette__mark" />
              {group.label}
              <small>{group.items.length}</small>
            </div>
            {group.items.map((type) => {
              const meta = NODE_META[type];
              return (
                <div
                  key={type}
                  className="sa-canvas-palette__item"
                  draggable
                  title={`${meta.label}：${meta.description}`}
                  onDragStart={(event) => onDragStart(event, type)}
                  onClick={() => onAdd(type)}
                >
                  <span className="sa-canvas-palette__icon">
                    <NodeIcon name={meta.icon} size={15} />
                  </span>
                  <span className="sa-canvas-palette__texts">
                    <span className="sa-canvas-palette__name">{meta.label}</span>
                    <span className="sa-canvas-palette__desc">{meta.description}</span>
                  </span>
                </div>
              );
            })}
          </div>
        ))}
      </div>
      <div className="sa-canvas-palette__hint">
        点击或拖入画布添加，新节点接到链路末尾；每个节点一进一出。
        点节点卡片展开参数，再点一次收起。
      </div>
    </aside>
  );
}

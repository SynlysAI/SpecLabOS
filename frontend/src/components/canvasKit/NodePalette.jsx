import React from "react";
import NodeIcon from "./icons";
import "./canvas-kit.css";

/**
 * 画布左侧的节点库，按分组渲染；点击或拖入画布添加。
 *
 * Args:
 *     props.groups: 分组列表，每项含 key、label、color、items；item 含 key、type、data、label、description、icon。
 *     props.onAdd: 点击添加的回调，参数是被点的节点库条目。
 *     props.onDragStart: 开始拖拽的回调，参数是事件与节点库条目。
 *     props.hint: 面板底部的操作提示。
 *
 * Returns:
 *     节点库面板。
 */
export default function NodePalette({ groups, onAdd, onDragStart, hint }) {
  const visible = (groups || []).filter((group) => group.items.length);
  return (
    <aside className="sa-canvas-palette">
      <div className="sa-canvas-palette__scroll">
        {visible.map((group) => (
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
            {group.items.map((item) => (
              <div
                key={item.key || item.type}
                className="sa-canvas-palette__item"
                draggable
                title={`${item.label}：${item.description || ""}`}
                onDragStart={(event) => onDragStart(event, item)}
                onClick={() => onAdd(item)}
              >
                <span className="sa-canvas-palette__icon">
                  <NodeIcon name={item.icon} size={15} />
                </span>
                <span className="sa-canvas-palette__texts">
                  <span className="sa-canvas-palette__name">{item.label}</span>
                  <span className="sa-canvas-palette__desc">{item.description}</span>
                </span>
              </div>
            ))}
          </div>
        ))}
      </div>
      {hint ? <div className="sa-canvas-palette__hint">{hint}</div> : null}
    </aside>
  );
}

import React from "react";
import { CheckCircleFilled, ClusterOutlined, QuestionCircleOutlined } from "@ant-design/icons";
import { Modal, Tag, Typography } from "antd";
// 样式随组件走：选设备窗口的卡片样式由内核提供，这里复用同一套
import "../canvasKit/canvas-kit.css";
import "./multi-station.css";

/**
 * 多工站流程的第一步：选一个工站群，也可以不选只做演示编排。
 *
 * Args:
 *     props.open: 是否显示。
 *     props.groups: 后端配置的工站群列表。
 *     props.value: 当前选中的工站群标识；空串表示选了「暂不选择」；undefined 表示还没选。
 *     props.onChange: 选中项变化回调，参数是工站群标识或空串。
 *     props.onCancel: 取消回调。
 *     props.onOk: 确认回调。
 *
 * Returns:
 *     弹窗元素。
 */
export default function StationGroupPicker({ open, groups, value, onChange, onCancel, onOk }) {
  const picked = value !== undefined && value !== null;

  /**
   * 渲染一张可选的卡片：一行一个，第一行是名称，第二行是数量与说明。
   *
   * Args:
   *     props: 卡片内容，含 key、selected、icon、name、meta、description、tag、onPick；tag 可省略。
   */
  function renderCard({ key, selected, icon, name, meta, description, tag, onPick }) {
    const detail = [meta, description].filter(Boolean).join(" · ");
    return (
      <div
        key={key}
        className={`sa-canvas-picker__item ms-group-option${selected ? " is-selected" : ""}`}
        onClick={onPick}
      >
        <div className="sa-canvas-picker__thumb ms-group-option__thumb">{icon}</div>
        <div className="sa-canvas-picker__body">
          <div className="ms-group-option__name">
            <span className="sa-canvas-picker__name">{name}</span>
            {tag ? <Tag color={selected ? "blue" : "default"}>{tag}</Tag> : null}
          </div>
          <div className="ms-group-option__detail" title={detail}>
            {detail}
          </div>
        </div>
        <span className={`ms-group-option__check${selected ? " is-on" : ""}`}>
          {selected ? <CheckCircleFilled /> : null}
        </span>
      </div>
    );
  }

  return (
    <Modal
      title="选择工站群"
      rootClassName="sa-canvas-picker-modal"
      open={open}
      onCancel={onCancel}
      onOk={onOk}
      okText="开始编排"
      cancelText="取消"
      okButtonProps={{ disabled: !picked }}
      width={640}
      destroyOnClose
    >
      <Typography.Paragraph type="secondary">
        工站群决定这个流程能用哪些设备工站，以及 AGV 转运调用哪套调度系统和小车。
      </Typography.Paragraph>
      <div className="sa-canvas-picker__group-title">工站群</div>
      {groups.length ? (
        <div className="sa-canvas-picker__list ms-group-picker__list">
          {groups.map((group) =>
            renderCard({
              key: group.group_id,
              selected: value === group.group_id,
              icon: <ClusterOutlined />,
              name: group.name,
              meta: `${group.stations?.length || 0} 个工站 · ${group.agvs?.length || 0} 台小车`,
              description: group.description || "在 config/station_groups.yaml 里补充这个工站群的说明",
              onPick: () => onChange(group.group_id),
            })
          )}
        </div>
      ) : (
        <div className="sa-canvas-picker__empty">
          后端还没有配置工站群。按 config/station_groups.example.yaml 准备 config/station_groups.yaml
          并重启后端，就能在这里选。
        </div>
      )}
      <div className="sa-canvas-picker__group-title">不选工站群</div>
      <div className="sa-canvas-picker__list ms-group-picker__list">
        {renderCard({
          key: "__none__",
          selected: value === "",
          icon: <QuestionCircleOutlined />,
          name: "暂不选择",
          meta: "只用平台里的全部设备做演示编排",
          description: "可以编排和模拟演练；AGV 转运不会真实下发给调度系统",
          tag: "仅演示",
          onPick: () => onChange(""),
        })}
      </div>
    </Modal>
  );
}

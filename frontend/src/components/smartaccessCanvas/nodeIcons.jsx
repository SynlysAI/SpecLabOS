import React from "react";
import {
  AimOutlined,
  CheckCircleOutlined,
  EditOutlined,
  EnterOutlined,
  HourglassOutlined,
  KeyOutlined,
  PlayCircleOutlined,
  ScanOutlined,
  SelectOutlined,
} from "@ant-design/icons";

const ICONS = {
  start: PlayCircleOutlined,
  end: CheckCircleOutlined,
  click: AimOutlined,
  double_click: SelectOutlined,
  type: EditOutlined,
  hotkey: KeyOutlined,
  press_enter: EnterOutlined,
  ocr: ScanOutlined,
  wait: HourglassOutlined,
};

/**
 * 节点图标：按动作类型取图标。
 *
 * Args:
 *     props.name: nodeLibrary 里 NODE_META 的 icon 名。
 *     props.size: 图标尺寸（像素），默认 14。
 *
 * Returns:
 *     图标元素；未知名称返回 null。
 */
export default function NodeIcon({ name, size = 14 }) {
  const Icon = ICONS[name];
  return Icon ? <Icon style={{ fontSize: size }} /> : null;
}

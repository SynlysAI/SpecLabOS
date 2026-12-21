import React from "react";
import {
  AimOutlined,
  CarOutlined,
  CheckCircleOutlined,
  ClusterOutlined,
  ContainerOutlined,
  ControlOutlined,
  EditOutlined,
  EnterOutlined,
  ExperimentOutlined,
  HomeOutlined,
  HourglassOutlined,
  KeyOutlined,
  PartitionOutlined,
  PlayCircleOutlined,
  RightCircleOutlined,
  ScanOutlined,
  SearchOutlined,
  SelectOutlined,
  SwapOutlined,
  ThunderboltOutlined,
  UserOutlined,
} from "@ant-design/icons";

const ICONS = {
  start: PlayCircleOutlined,
  end: CheckCircleOutlined,
  click: AimOutlined,
  double_click: SelectOutlined,
  right_click: RightCircleOutlined,
  type: EditOutlined,
  hotkey: KeyOutlined,
  press_enter: EnterOutlined,
  ocr: ScanOutlined,
  wait: HourglassOutlined,
  capability: ThunderboltOutlined,
  task: ExperimentOutlined,
  control: ControlOutlined,
  query: SearchOutlined,
  station: ClusterOutlined,
  warehouse: ContainerOutlined,
  agv: CarOutlined,
  transfer: SwapOutlined,
  dock: HomeOutlined,
  human: UserOutlined,
  subgraph: PartitionOutlined,
};

/**
 * 登记额外的图标，供各画布扩展。
 *
 * Args:
 *     icons: 图标映射，键是图标名，值是 antd 图标组件。
 */
export function registerIcons(icons) {
  Object.assign(ICONS, icons);
}

/**
 * 节点图标：按图标名取图标。
 *
 * Args:
 *     props.name: 节点登记项里的 icon 名。
 *     props.size: 图标尺寸（像素），默认 14。
 *
 * Returns:
 *     图标元素；未知名称返回 null。
 */
export default function NodeIcon({ name, size = 14 }) {
  const Icon = ICONS[name];
  return Icon ? <Icon style={{ fontSize: size }} /> : null;
}

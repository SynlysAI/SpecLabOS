import { ACTION_GROUPS, NODE_META, describeNode, isActionType } from "./nodeLibrary";
import StepNodeForm from "./StepNodeForm";
import * as canvasModel from "./canvasModel";
import { buildInitialFlow } from "../canvasKit/graphRules";

/** SmartAccess 画布的全部节点类型，节点类型即动作。 */
export const SA_NODE_TYPES = [
  "start",
  "end",
  "click",
  "double_click",
  "right_click",
  "type",
  "hotkey",
  "press_enter",
  "ocr",
  "wait",
];

/** 节点库面板底部的操作提示。 */
export const SA_PALETTE_HINT =
  "点击或拖入画布添加，新节点接到链路末尾；每个节点一进一出。点节点卡片展开参数，再点一次收起。";

/** SmartAccess 画布的节点登记项，键是节点类型。 */
export const saNodeMeta = Object.fromEntries(
  SA_NODE_TYPES.map((type) => [
    type,
    {
      kind: NODE_META[type].kind,
      label: NODE_META[type].label,
      color: NODE_META[type].color,
      icon: NODE_META[type].icon,
      summarize: (data, nodeType) => describeNode(nodeType, data),
      FormComponent: NODE_META[type].kind === "action" ? StepNodeForm : null,
    },
  ])
);

/**
 * 构造节点库面板的分组。
 *
 * Returns:
 *     按动作分组的节点库条目。
 */
export function buildSaPaletteGroups() {
  return ACTION_GROUPS.map((group) => ({
    key: group.key,
    label: group.label,
    color: group.color,
    items: group.items.map((type) => ({
      key: type,
      type,
      label: NODE_META[type].label,
      description: NODE_META[type].description,
      icon: NODE_META[type].icon,
    })),
  }));
}

/**
 * 构造 SmartAccess 画布的图规则。
 *
 * Args:
 *     deviceId: 设备 ID，写进画布 JSON 的 device_id。
 *
 * Returns:
 *     画布编辑器需要的图规则函数集合。
 */
export function buildSaModel(deviceId) {
  return {
    isActionType,
    canConnect: canvasModel.canConnect,
    applyConnection: canvasModel.applyConnection,
    chainOrder: canvasModel.chainOrder,
    insertNode: canvasModel.insertNodeAtEnd,
    removeNode: canvasModel.removeNode,
    applyDeletion: canvasModel.applyDeletion,
    autoLayout: canvasModel.autoLayout,
    applySeq: canvasModel.applySeq,
    serialize: (nodes, edges) => canvasModel.serializeGraph(deviceId || "", nodes, edges),
    buildInitialFlow,
    graphToFlow: canvasModel.graphToFlow,
  };
}

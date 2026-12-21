/** 画布 JSON 的格式标识。 */
export const CANVAS_FORMAT = "sa-canvas/v1";

/** 起止节点的强调色。 */
const TERMINAL_COLOR = "#0f766e";

/** 节点库分组，按动作组织；color 是该组在节点库、节点卡片与连接点上的强调色。 */
export const ACTION_GROUPS = [
  {
    key: "mouse",
    label: "鼠标键盘",
    color: "#0d4f8c",
    items: ["click", "double_click", "right_click", "hotkey", "press_enter"],
  },
  { key: "input", label: "输入", color: "#c2410c", items: ["type"] },
  { key: "vision", label: "识别", color: "#6d28d9", items: ["ocr"] },
  { key: "flow", label: "等待", color: "#0f766e", items: ["wait"] },
];

/**
 * 每种节点的展示信息。kind 为 terminal 的是起止节点，其余是动作节点；
 * color 用于节点卡片与连接点的强调色，icon 是 nodeIcons 里的图标名，
 * description 是节点库里的一行说明。
 */
export const NODE_META = {
  start: {
    label: "开始",
    kind: "terminal",
    color: TERMINAL_COLOR,
    icon: "start",
  },
  end: {
    label: "结束",
    kind: "terminal",
    color: TERMINAL_COLOR,
    icon: "end",
  },
  click: {
    label: "单击",
    kind: "action",
    hasAnchor: true,
    color: "#0d4f8c",
    icon: "click",
    description: "点击锚点所在位置",
  },
  double_click: {
    label: "双击",
    kind: "action",
    hasAnchor: true,
    color: "#0d4f8c",
    icon: "double_click",
    description: "双击锚点所在位置",
  },
  right_click: {
    label: "右键单击",
    kind: "action",
    hasAnchor: true,
    color: "#0d4f8c",
    icon: "right_click",
    description: "右键点击锚点所在位置",
  },
  type: {
    label: "输入",
    kind: "action",
    hasAnchor: true,
    color: "#c2410c",
    icon: "type",
    description: "填写文本或递增编号",
  },
  hotkey: {
    label: "快捷键",
    kind: "action",
    hasAnchor: true,
    color: "#0d4f8c",
    icon: "hotkey",
    description: "发送快捷键，如 ctrl+v",
  },
  press_enter: {
    label: "回车",
    kind: "action",
    hasAnchor: true,
    color: "#0d4f8c",
    icon: "press_enter",
    description: "按一次回车",
  },
  ocr: {
    label: "OCR 识别",
    kind: "action",
    hasAnchor: true,
    color: "#6d28d9",
    icon: "ocr",
    description: "读取观测区文字并判断",
  },
  wait: {
    label: "等待",
    kind: "action",
    hasAnchor: false,
    color: "#0f766e",
    icon: "wait",
    description: "固定等待一段时间",
  },
};

/** OCR 匹配方式选项。 */
export const OCR_MATCH_MODES = [
  { value: "contains", label: "包含" },
  { value: "equals", label: "完全相等" },
  { value: "regex", label: "正则" },
  { value: "not_empty", label: "非空" },
];

const OCR_MATCH_LABELS = Object.fromEntries(
  OCR_MATCH_MODES.map((item) => [item.value, item.label])
);

/** 递增规则的默认值，与站端工作流契约一致。 */
export const DEFAULT_INCREMENT_RULE = {
  pattern: "{device_id}-{author}-{date}-{counter:03d}",
  start: 1,
  width: 3,
  sequence_key: "default",
  date_format: "%Y%m%d",
  min_value: null,
  max_value: null,
  cycle: false,
};

/**
 * 判断节点类型是否为动作节点。
 *
 * Args:
 *     type: 节点类型。
 *
 * Returns:
 *     是动作节点时返回 true。
 */
export function isActionType(type) {
  return NODE_META[type]?.kind === "action";
}

/**
 * 生成某种动作节点的默认数据。
 *
 * Args:
 *     type: 节点类型。
 *
 * Returns:
 *     节点 data 的默认值。
 */
export function createNodeData(type) {
  if (!isActionType(type)) {
    return {};
  }
  const data = { waitSeconds: 1, requiresConfirmation: false };
  if (type === "wait") {
    return data;
  }
  data.viewId = "main";
  data.anchorId = undefined;
  if (type === "type") {
    data.value = "";
    data.inputMode = "free";
  }
  if (type === "hotkey") {
    data.value = "";
  }
  if (type === "ocr") {
    data.matchMode = "not_empty";
    data.expectedText = "";
    data.timeoutSeconds = 10;
    data.pollIntervalSeconds = 0.5;
  }
  return data;
}

/**
 * 生成节点卡片头部的标题与一行说明。
 *
 * 有锚点的动作以锚点为标题、以「动作 · 参数」为说明，一眼能看出操作的是哪个位置；
 * 没选锚点时以动作为标题并提示未选锚点。
 *
 * Args:
 *     type: 节点类型。
 *     data: 节点数据。
 *
 * Returns:
 *     含 title 与 detail 的对象。
 */
export function describeNode(type, data = {}) {
  const meta = NODE_META[type] || { label: type };
  const params = describeParams(type, data);
  if (!meta.hasAnchor) {
    return { title: meta.label, detail: params };
  }
  if (!data.anchorId) {
    return { title: meta.label, detail: "未选锚点" };
  }
  const view = data.viewId && data.viewId !== "main" ? data.viewId : "";
  return {
    title: data.anchorId,
    detail: [meta.label, view, params].filter(Boolean).join(" · "),
  };
}

/**
 * 生成节点折叠时显示的参数摘要。
 *
 * Args:
 *     type: 节点类型。
 *     data: 节点数据。
 *
 * Returns:
 *     一行摘要文本。
 */
export function summarizeNode(type, data = {}) {
  const { title, detail } = describeNode(type, data);
  return [title, detail].filter(Boolean).join(" · ") || "待配置";
}

/**
 * 生成动作本身的参数说明，不含锚点与视图。
 *
 * Args:
 *     type: 节点类型。
 *     data: 节点数据。
 *
 * Returns:
 *     参数说明；没有参数时为空字符串。
 */
function describeParams(type, data = {}) {
  if (type === "type") {
    return data.inputMode === "incrementing" ? "递增式" : data.value || "未填写";
  }
  if (type === "hotkey") {
    return data.value || "未填写";
  }
  if (type === "ocr") {
    return [OCR_MATCH_LABELS[data.matchMode] || "", data.expectedText || ""]
      .filter(Boolean)
      .join(" ");
  }
  if (type === "wait") {
    return `${data.waitSeconds ?? 1} 秒`;
  }
  return "";
}

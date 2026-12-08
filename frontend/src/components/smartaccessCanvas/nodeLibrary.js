/** 画布 JSON 的格式标识。 */
export const CANVAS_FORMAT = "sa-canvas/v1";

/** 节点库分组，按动作组织。 */
export const ACTION_GROUPS = [
  { key: "mouse", label: "鼠标键盘", items: ["click", "double_click", "hotkey", "press_enter"] },
  { key: "input", label: "输入", items: ["type"] },
  { key: "vision", label: "识别", items: ["ocr"] },
  { key: "flow", label: "等待", items: ["wait"] },
];

/** 每种节点的展示信息。kind 为 terminal 的是起止节点，其余是动作节点。 */
export const NODE_META = {
  start: { label: "开始", kind: "terminal" },
  end: { label: "结束", kind: "terminal" },
  click: { label: "单击", kind: "action", hasAnchor: true },
  double_click: { label: "双击", kind: "action", hasAnchor: true },
  type: { label: "输入", kind: "action", hasAnchor: true },
  hotkey: { label: "快捷键", kind: "action", hasAnchor: true },
  press_enter: { label: "回车", kind: "action", hasAnchor: true },
  ocr: { label: "OCR 识别", kind: "action", hasAnchor: true },
  wait: { label: "等待", kind: "action", hasAnchor: false },
};

/** OCR 匹配方式选项。 */
export const OCR_MATCH_MODES = [
  { value: "contains", label: "包含" },
  { value: "equals", label: "完全相等" },
  { value: "regex", label: "正则" },
  { value: "not_empty", label: "非空" },
  { value: "none", label: "不判断" },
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
  const parts = [];
  if (type !== "wait") {
    parts.push(
      [data.viewId && data.viewId !== "main" ? data.viewId : "", data.anchorId || "未选锚点"]
        .filter(Boolean)
        .join(" / ")
    );
  }
  if (type === "type") {
    parts.push(data.inputMode === "incrementing" ? "递增式" : data.value || "未填写");
  }
  if (type === "hotkey") {
    parts.push(data.value || "未填写");
  }
  if (type === "ocr") {
    parts.push(
      [OCR_MATCH_LABELS[data.matchMode] || "", data.expectedText || ""]
        .filter(Boolean)
        .join(" ")
    );
  }
  if (type === "wait") {
    parts.push(`${data.waitSeconds ?? 1} 秒`);
  }
  return parts.filter(Boolean).join(" · ") || "待配置";
}

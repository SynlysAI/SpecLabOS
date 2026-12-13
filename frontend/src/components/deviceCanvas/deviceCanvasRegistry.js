import { KIND_COLORS, WAIT_SECONDS_DEFAULT, createCapabilitySummarizer } from "./deviceCanvasNodes";
import CapabilityNodeForm from "./CapabilityNodeForm";

/** API 设备画布的全部节点类型。 */
export const DEVICE_NODE_TYPES = ["start", "end", "capability", "wait"];

/**
 * 构造 API 设备画布的节点登记项。
 *
 * Args:
 *     catalog: 设备能力目录；摘要要用它查动作名与任务类型。
 *
 * Returns:
 *     节点登记项，键是节点类型。
 */
export function buildDeviceNodeMeta(catalog) {
  return {
    start: { kind: "terminal", label: "开始", color: "#0f766e", icon: "start" },
    end: { kind: "terminal", label: "结束", color: "#0f766e", icon: "end" },
    capability: {
      kind: "action",
      label: "能力",
      color: KIND_COLORS.legacy,
      icon: "capability",
      showId: true,
      expandedWidth: 400,
      summarize: createCapabilitySummarizer(catalog),
      FormComponent: CapabilityNodeForm,
    },
    wait: {
      kind: "action",
      label: "等待",
      color: KIND_COLORS.wait,
      icon: "wait",
      showId: true,
      expandedWidth: 296,
      summarize: (data) => ({
        title: "等待",
        detail: `${data?.waitSeconds ?? WAIT_SECONDS_DEFAULT} 秒`,
      }),
      FormComponent: CapabilityNodeForm,
    },
  };
}

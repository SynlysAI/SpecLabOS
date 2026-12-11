import { createContext, useContext } from "react";

/** 画布内节点可用的操作与只读信息。 */
export const CanvasActionsContext = createContext(null);

/**
 * 读取画布操作上下文。
 *
 * Returns:
 *     { updateNodeData, removeNode, issues, readOnly, getNodeMeta, getPreviousNodes, 各画布自己的附加信息 }；
 *     在画布外使用时为 null。
 */
export function useCanvasActions() {
  return useContext(CanvasActionsContext);
}

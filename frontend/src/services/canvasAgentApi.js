import { http } from "./http";

/** Agent 编排要等大模型返回，超时单独放宽到 2 分钟。 */
const COMPOSE_TIMEOUT_MS = 120000;

/**
 * 调后端 Agent 编排接口，按自然语言描述生成画布 JSON。
 *
 * Args:
 *     payload: { canvas_type, messages, current_graph, context }。
 *
 * Returns:
 *     { reply, graph, steps_summary, warnings }。
 */
export async function composeCanvasAgent(payload) {
  const response = await http.post("/api/canvas-agent/compose", payload, {
    timeout: COMPOSE_TIMEOUT_MS,
  });
  return response.data;
}

/**
 * 从接口错误里取一句可读提示。
 *
 * Args:
 *     error: axios 请求异常对象。
 *     fallback: 兜底提示。
 *
 * Returns:
 *     可读的错误文本。
 */
export function canvasAgentErrorText(error, fallback) {
  const detail = error?.response?.data?.detail;
  if (typeof detail === "string" && detail.trim()) {
    return detail;
  }
  if (error?.code === "ECONNABORTED") {
    return "大模型响应超时，请稍后重试";
  }
  return fallback;
}

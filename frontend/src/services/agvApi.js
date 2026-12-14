import { http } from "./http";

/**
 * 读取工站群配置：工站、小车与它们的实时状态。
 *
 * Returns:
 *     工站群列表，空列表表示后端还没有配置工站群。
 */
export async function fetchStationGroups() {
  const response = await http.get("/api/agv/station-groups");
  return response.data.items || [];
}

/**
 * 下发一次 AGV 转运：从起点工站送到终点工站。
 *
 * Args:
 *     payload: { group_id, source_station, target_station, action, owner, sample_id, carrier_id,
 *                timeout_seconds, ref, vendor_params }。
 *
 * Returns:
 *     转运记录，含转运编号、状态、告警与事件流水。
 */
export async function runAgvTransport(payload) {
  const response = await http.post("/api/agv/transports", payload);
  return response.data;
}

/**
 * 读取一条转运记录的最新进度。
 *
 * Args:
 *     transportId: 转运编号。
 *
 * Returns:
 *     转运记录。
 */
export async function fetchAgvTransport(transportId) {
  const response = await http.get(`/api/agv/transports/${encodeURIComponent(transportId)}`);
  return response.data;
}

/**
 * 取消一次转运。
 *
 * Args:
 *     transportId: 转运编号。
 *
 * Returns:
 *     取消后的转运记录。
 */
export async function cancelAgvTransport(transportId) {
  const response = await http.post(`/api/agv/transports/${encodeURIComponent(transportId)}/cancel`);
  return response.data;
}

/** 转运的终态：到这些状态后不再轮询。 */
export const AGV_TERMINAL_STATUSES = ["SUCCEEDED", "FAILED", "CANCELED"];

/** 转运状态的中文名。 */
export const AGV_STATUS_LABELS = {
  PENDING: "已创建",
  SUBMITTED: "已受理",
  PICKING: "已到取料点",
  PICKED: "已取料",
  DELIVERING: "已到放料点",
  CANCELING: "取消中",
  SUCCEEDED: "已送达",
  FAILED: "失败",
  CANCELED: "已取消",
};

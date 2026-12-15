import { http } from "./http";

/**
 * 读取设备的画布能力目录。
 *
 * Args:
 *     deviceKey: 设备唯一标识。
 *
 * Returns:
 *     设备能力目录，含能力、任务类型与目录版本。
 */
export async function fetchDeviceCatalog(deviceKey) {
  const response = await http.get(`/api/devices/${encodeURIComponent(deviceKey)}/catalog`);
  return response.data;
}

/**
 * 校验 API 设备画布，不落库。
 *
 * Args:
 *     deviceKey: 画布所属的设备。
 *     graph: 画布 JSON。
 *
 * Returns:
 *     校验结果 { ok, issues }。
 */
export async function validateDeviceCanvas(deviceKey, graph) {
  const response = await http.post("/api/workflow-canvas/validate", {
    device_key: deviceKey,
    graph,
  });
  return response.data;
}

/**
 * 校验并把 API 设备画布保存为模板版本；overwrite 为 true 时同版本已存在则覆盖。
 *
 * Args:
 *     payload: { template_id, template_version, device_key, name, remark, overwrite, graph }。
 *
 * Returns:
 *     入库后的模板详情。
 */
export async function saveDeviceCanvasTemplate(payload) {
  const response = await http.post("/api/workflow-canvas/save", payload);
  return response.data;
}

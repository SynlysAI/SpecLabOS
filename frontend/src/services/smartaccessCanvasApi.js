import { http } from "./http";

/**
 * 获取 SmartAccess 接入的设备列表。
 *
 * Returns:
 *     设备列表，每项含 device_id、node_id、name、anchors_revision。
 */
export async function fetchSmartAccessDevices() {
  const response = await http.get("/api/smartaccess/devices");
  return response.data.items || [];
}

/**
 * 获取一台 SmartAccess 接入设备的详情，含锚点配置。
 *
 * Args:
 *     deviceId: 设备 ID。
 *
 * Returns:
 *     设备详情。
 */
export async function fetchSmartAccessDevice(deviceId) {
  const response = await http.get(
    `/api/smartaccess/devices/${encodeURIComponent(deviceId)}`
  );
  return response.data;
}

/**
 * 校验画布，不落库。
 *
 * Args:
 *     deviceId: 设备 ID。
 *     graph: 画布 JSON。
 *
 * Returns:
 *     校验结果，含 ok 与 issues（node_id、field、message）。
 */
export async function validateSmartAccessCanvas(deviceId, graph) {
  const response = await http.post("/api/smartaccess/canvas/validate", {
    device_id: deviceId,
    graph,
  });
  return response.data;
}

/**
 * 校验并保存画布为云端模板版本；overwrite 为 true 时同版本已存在则覆盖。
 *
 * Args:
 *     payload: template_id、template_version、device_id、name、remark、overwrite、graph。
 *
 * Returns:
 *     模板详情。
 *
 * Throws:
 *     版本已存在（或该版本由站端发布）时 axios 异常的 response.data.detail 为
 *     {message, next_version}；标识不合法为 400；校验不通过为 422，detail 为 issues 数组。
 */
export async function saveSmartAccessCanvasTemplate(payload) {
  const response = await http.post("/api/smartaccess/canvas/save", payload);
  return response.data;
}

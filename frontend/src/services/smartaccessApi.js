import { http } from "./http";

/**
 * 获取 SmartAccess 模板详情。
 *
 * Args:
 *     templateId: 模板 ID。
 *     templateVersion: 模板版本。
 *     sourceDeviceId: 发布模板的执行端 ID，用于区分不同执行端的同名模板。
 *
 * Returns:
 *     模板详情。
 */
export async function fetchSmartAccessTemplateDetail(
  templateId,
  templateVersion,
  sourceDeviceId
) {
  const response = await http.get(
    `/api/smartaccess/templates/${templateId}/versions/${templateVersion}`,
    { params: { source_device_id: sourceDeviceId || undefined } }
  );
  return response.data;
}

/**
 * 删除 SmartAccess 模板。
 *
 * Args:
 *     templateId: 模板 ID。
 *     templateVersion: 模板版本。
 *     sourceDeviceId: 发布模板的执行端 ID，仅删除该执行端的记录。
 */
export async function deleteSmartAccessTemplate(
  templateId,
  templateVersion,
  sourceDeviceId
) {
  const response = await http.delete(
    `/api/smartaccess/templates/${templateId}/versions/${templateVersion}`,
    { params: { source_device_id: sourceDeviceId || undefined } }
  );
  return response.data;
}

/**
 * 发起 SmartAccess 远程运行。
 *
 * Args:
 *     payload: 运行创建请求。
 *
 * Returns:
 *     运行创建结果。
 */
export async function createSmartAccessRun(payload) {
  const response = await http.post("/api/smartaccess/runs", payload);
  return response.data;
}

/**
 * 获取 SmartAccess 执行端节点列表及在线状态。
 *
 * Returns:
 *     节点列表,每项包含 node_id、status、last_heartbeat_at 等。
 */
export async function fetchSmartAccessNodes() {
  const response = await http.get("/api/smartaccess/nodes");
  return response.data.items || [];
}

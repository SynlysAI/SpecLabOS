import { http } from "./http";

/**
 * 获取 SmartAccess 模板列表。
 *
 * Args:
 *     filters: 查询筛选条件。
 *
 * Returns:
 *     模板列表。
 */
export async function fetchSmartAccessTemplates(filters = {}) {
  const response = await http.get("/api/smartaccess/templates", {
    params: {
      keyword: filters.keyword || undefined,
      device_id: filters.device_id || undefined,
      status: filters.status && filters.status !== "all" ? filters.status : undefined,
      source: filters.source && filters.source !== "all" ? filters.source : undefined,
    },
  });
  return response.data.items || [];
}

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
 * 获取 SmartAccess 运行记录列表。
 *
 * Args:
 *     filters: 查询筛选条件。
 *
 * Returns:
 *     运行记录列表。
 */
export async function fetchSmartAccessRuns(filters = {}) {
  const response = await http.get("/api/smartaccess/runs", {
    params: {
      keyword: filters.keyword || undefined,
      status: filters.status && filters.status !== "all" ? filters.status : undefined,
    },
  });
  return response.data.items || [];
}

/**
 * 获取 SmartAccess 运行详情。
 *
 * Args:
 *     runId: 运行编号。
 *
 * Returns:
 *     单条运行详情。
 */
export async function fetchSmartAccessRunDetail(runId) {
  const response = await http.get(`/api/smartaccess/runs/${runId}`);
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

/**
 * 人工确认把数据文件绑定到 SmartAccess 运行。
 *
 * Args:
 *     runId: 运行编号。
 *     fileId: 数据文件 ID。
 *
 * Returns:
 *     绑定结果。
 */
export async function bindSmartAccessDataFile(runId, fileId) {
  const response = await http.post(
    `/api/smartaccess/runs/${runId}/data-bindings`,
    { file_id: fileId }
  );
  return response.data;
}

/**
 * 解除数据文件与 SmartAccess 运行的绑定。
 *
 * Args:
 *     runId: 运行编号。
 *     fileId: 数据文件 ID。
 *
 * Returns:
 *     解绑结果。
 */
export async function unbindSmartAccessDataFile(runId, fileId) {
  const response = await http.delete(
    `/api/smartaccess/runs/${runId}/data-bindings/${fileId}`
  );
  return response.data;
}

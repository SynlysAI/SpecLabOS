import { http } from "./http";

/**
 * 获取运行记录列表，API 接入与 SmartAccess 接入的任务都在里面。
 *
 * Args:
 *     filters: 查询筛选条件，keyword、status、source。
 *
 * Returns:
 *     运行记录列表。
 */
export async function fetchWorkflowRuns(filters = {}) {
  const response = await http.get("/api/workflow-runs", {
    params: {
      keyword: filters.keyword || undefined,
      status: filters.status && filters.status !== "all" ? filters.status : undefined,
      source: filters.source && filters.source !== "all" ? filters.source : undefined,
    },
  });
  return response.data.items || [];
}

/**
 * 获取运行详情。
 *
 * Args:
 *     runId: 运行编号。
 *
 * Returns:
 *     单条运行详情。
 */
export async function fetchWorkflowRunDetail(runId) {
  const response = await http.get(`/api/workflow-runs/${runId}`);
  return response.data;
}

/**
 * 基于工作流模板创建一次运行。
 *
 * Args:
 *     payload: { template_id, template_version, runtime_inputs }。
 *
 * Returns:
 *     { run_id, status }。
 */
export async function createWorkflowRun({
  template_id,
  template_version,
  runtime_inputs = {},
}) {
  const response = await http.post("/api/workflow-runs", {
    template_id,
    template_version,
    runtime_inputs,
  });
  return response.data;
}

/**
 * 把数据文件绑定到任务运行。
 *
 * Args:
 *     runId: 运行编号。
 *     fileId: 数据文件 ID。
 *
 * Returns:
 *     绑定后的文件信息。
 */
export async function bindRunDataFile(runId, fileId) {
  const response = await http.post(`/api/workflow-runs/${runId}/data-bindings`, {
    file_id: fileId,
  });
  return response.data;
}

/**
 * 解除数据文件与任务运行的绑定。
 *
 * Args:
 *     runId: 运行编号。
 *     fileId: 数据文件 ID。
 *
 * Returns:
 *     解绑后的文件信息。
 */
export async function unbindRunDataFile(runId, fileId) {
  const response = await http.delete(
    `/api/workflow-runs/${runId}/data-bindings/${fileId}`
  );
  return response.data;
}

import { http } from "./http";

/**
 * 读取统一的工作流模板列表。
 *
 * Args:
 *     filters: 筛选条件，keyword、access_type、source；取 all 或留空表示不过滤。
 *
 * Returns:
 *     模板列表，API 模板与 SmartAccess 模板都在里面。
 */
export async function fetchWorkflowTemplates(filters = {}) {
  const response = await http.get("/api/workflow-templates", {
    params: {
      keyword: filters.keyword || undefined,
      access_type:
        filters.access_type && filters.access_type !== "all"
          ? filters.access_type
          : undefined,
      source: filters.source && filters.source !== "all" ? filters.source : undefined,
    },
  });
  return response.data.items || [];
}

/**
 * 读取 API 模板详情。
 *
 * Args:
 *     templateId: 模板 ID。
 *     templateVersion: 模板版本。
 *
 * Returns:
 *     含画布布局、工作流步骤与运行时输入键的模板详情。
 */
export async function fetchWorkflowTemplateDetail(templateId, templateVersion) {
  const response = await http.get(
    `/api/workflow-templates/${encodeURIComponent(templateId)}/versions/${encodeURIComponent(templateVersion)}`
  );
  return response.data;
}

/**
 * 删除 API 模板版本。
 *
 * Args:
 *     templateId: 模板 ID。
 *     templateVersion: 模板版本。
 *
 * Returns:
 *     接口返回的结果。
 */
export async function deleteWorkflowTemplate(templateId, templateVersion) {
  const response = await http.delete(
    `/api/workflow-templates/${encodeURIComponent(templateId)}/versions/${encodeURIComponent(templateVersion)}`
  );
  return response.data;
}

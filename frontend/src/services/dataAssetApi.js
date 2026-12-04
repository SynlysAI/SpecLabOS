import { http } from "./http";

/**
 * 获取 SmartDataHub 数据资产概览。
 *
 * Returns:
 *     数据资产全量统计与分布信息。
 */
export async function fetchDataAssetOverview() {
  const response = await http.get("/api/data/overview");
  return response.data || {};
}

/**
 * 获取 SmartDataHub 按设备聚合的数据统计。
 *
 * Returns:
 *     overall 与设备统计列表。
 */
export async function fetchDataDeviceStats() {
  const response = await http.get("/api/data/device-stats");
  return {
    overall: response.data?.overall || {},
    items: response.data?.items || []
  };
}

/**
 * 获取 SmartDataHub 数据资产列表。
 *
 * Args:
 *     filters: 资产筛选条件，含 keyword、device_id、collector_id、data_type、asset_kind、
 *         limit，以及入库时间边界 ingested_start / ingested_end（ISO 8601 文本）。
 *
 * Returns:
 *     数据资产列表与匹配总数。
 */
export async function fetchDataAssets(filters = {}) {
  const response = await http.get("/api/data/assets", {
    params: {
      keyword: filters.keyword || undefined,
      device_id: filters.device_id || undefined,
      collector_id: filters.collector_id || undefined,
      data_type: filters.data_type && filters.data_type !== "all" ? filters.data_type : undefined,
      asset_kind: filters.asset_kind && filters.asset_kind !== "all" ? filters.asset_kind : undefined,
      ingested_start: filters.ingested_start || undefined,
      ingested_end: filters.ingested_end || undefined,
      limit: filters.limit || 100
    }
  });
  return {
    items: response.data?.items || [],
    total: response.data?.total || 0
  };
}

/**
 * 获取指定数据资产的文件清单。
 *
 * Args:
 *     assetId: 数据资产 ID。
 *
 * Returns:
 *     文件明细列表。
 */
export async function fetchDataAssetFiles(assetId) {
  const response = await http.get(`/api/data/assets/${assetId}/files`, {
    params: { limit: 2000 }
  });
  return response.data?.items || [];
}

/**
 * 删除单个数据文件及其存储对象。
 *
 * Args:
 *     fileId: 数据文件 ID。
 *
 * Returns:
 *     删除摘要信息。
 */
export async function deleteDataAssetFile(fileId) {
  const response = await http.delete(`/api/data/files/${fileId}`);
  return response.data || {};
}

/**
 * 删除整个数据资产及其全部文件。
 *
 * Args:
 *     assetId: 数据资产 ID。
 *
 * Returns:
 *     删除摘要信息。
 */
export async function deleteDataAsset(assetId) {
  const response = await http.delete(`/api/data/assets/${assetId}`);
  return response.data || {};
}

/**
 * 下载单个数据文件到本地。
 *
 * Args:
 *     file: 含 file_id 和 filename 的文件记录。
 */
export async function downloadDataAssetFile(file) {
  const response = await http.get(`/api/data/files/${file.file_id}/download`, {
    responseType: "blob",
    timeout: 0
  });
  saveBlobAsFile(response.data, file.filename || file.file_id);
}

/**
 * 下载资产压缩包（zip）到本地。
 *
 * Args:
 *     asset: 含 asset_id 的资产记录。
 *     zipName: 保存使用的压缩包文件名。
 */
export async function downloadDataAssetZip(asset, zipName) {
  const response = await http.get(`/api/data/assets/${asset.asset_id}/download`, {
    responseType: "blob",
    timeout: 0
  });
  saveBlobAsFile(response.data, zipName);
}

/**
 * 把多个数据资产打包为一个 zip 并下载到本地。
 *
 * Args:
 *     assetIds: 数据资产 ID 列表。
 *     zipName: 保存使用的压缩包文件名。
 */
export async function downloadDataAssetsZip(assetIds, zipName) {
  try {
    const response = await http.post(
      "/api/data/assets/batch-download",
      { asset_ids: assetIds },
      { responseType: "blob", timeout: 0 }
    );
    saveBlobAsFile(response.data, zipName);
  } catch (error) {
    throw await restoreJsonErrorBody(error);
  }
}

/**
 * 把二进制请求的错误体从 Blob 还原为 JSON。
 *
 * 按二进制方式请求时，后端返回的错误详情也是 Blob，还原后调用方才能读到 detail。
 *
 * Args:
 *     error: 请求异常对象。
 *
 * Returns:
 *     错误体已还原的同一个异常对象；错误体不是 JSON 时原样返回。
 */
async function restoreJsonErrorBody(error) {
  const data = error?.response?.data;
  if (!(data instanceof Blob)) return error;
  try {
    error.response.data = JSON.parse(await data.text());
  } catch (parseError) {
    console.warn("下载接口的错误体不是 JSON", parseError);
  }
  return error;
}

/**
 * 把 Blob 内容保存为本地文件。
 *
 * Args:
 *     blob: 响应二进制内容。
 *     filename: 保存使用的文件名。
 */
function saveBlobAsFile(blob, filename) {
  const SAFE_FILENAME_PATTERN = /[\\/:*?"<>|]/g;
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename.replace(SAFE_FILENAME_PATTERN, "_") || "download";
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

import { http } from "./http";

/**
 * 获取设备列表。
 *
 * Returns:
 *     设备列表数据。
 */
export async function fetchDevices({ refreshStatus = false, includeSmartAccess = true } = {}) {
  const response = await http.get("/api/devices", {
    params: {
      refresh_status: refreshStatus,
      include_smartaccess: includeSmartAccess,
    },
    timeout: refreshStatus ? 10000 : 5000
  });
  return response.data.items;
}

/**
 * 获取单个设备详情。
 *
 * Args:
 *     deviceKey: 设备唯一标识。
 *
 * Returns:
 *     设备详情数据。
 */
export async function fetchDeviceDetail(deviceKey) {
  const response = await http.get(`/api/devices/${deviceKey}`);
  return response.data;
}

/**
 * 取消 SmartAccess 设备接入。
 *
 * Args:
 *     deviceKey: 带 smartaccess: 前缀的设备标识。
 *
 * Returns:
 *     取消结果。
 */
export async function cancelDeviceAccess(deviceKey) {
  const response = await http.delete(`/api/devices/${encodeURIComponent(deviceKey)}/access`);
  return response.data;
}

/**
 * 解析设备图片 URL。
 *
 * Args:
 *     imageUrl: 后端返回的图片路径。
 *
 * Returns:
 *     浏览器可直接访问的图片地址。
 */
export function resolveDeviceImageUrl(imageUrl) {
  if (!imageUrl) {
    return "";
  }
  const baseUrl =
    import.meta.env.VITE_API_BASE_URL ||
    (import.meta.env.DEV ? "http://127.0.0.1:8000" : "");
  return `${baseUrl}${imageUrl}`;
}

/**
 * 同步执行一个设备任务到结束：按标准接口下发、等待完成并取回结果。
 *
 * Args:
 *     deviceKey: 设备唯一标识。
 *     taskType: 任务类型，由设备的能力目录给出。
 *     params: 任务参数。
 *     timeoutSeconds: 最长等待秒数，默认 60。
 *
 * Returns:
 *     { task_id, status, result }，result 是任务结果的数据部分。
 */
export async function runDeviceTask(deviceKey, taskType, params, timeoutSeconds = 60) {
  const response = await http.post(
    `/api/devices/${deviceKey}/tasks/run`,
    { task_type: taskType, params, timeout_seconds: timeoutSeconds },
    { timeout: (timeoutSeconds + 10) * 1000 }
  );
  return response.data;
}

/** 多工站调度模板的本地存储：原型阶段先存在浏览器里，后续换成后端接口即可。 */

const STORAGE_KEY = "speclabos.multiStation.templates.v1";
const ORDER_KEY = "speclabos.multiStation.order.v1";

/**
 * 读出全部多工站模板。
 *
 * Returns:
 *     模板列表，按保存顺序排列；读不出来时为空列表。
 */
export function listMsTemplates() {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    const items = raw ? JSON.parse(raw) : {};
    const order = JSON.parse(window.localStorage.getItem(ORDER_KEY) || "[]");
    return order
      .map((key) => items[key])
      .filter(Boolean)
      .map(normalizeTemplate);
  } catch (error) {
    return [];
  }
}

/**
 * 按模板 ID 取最新版本的模板。
 *
 * Args:
 *     templateId: 模板 ID。
 *
 * Returns:
 *     模板记录；不存在时为 null。
 */
export function getMsTemplate(templateId) {
  return listMsTemplates().find((item) => item.template_id === templateId) || null;
}

/**
 * 取某个模板指定版本的记录。
 *
 * Args:
 *     templateId: 模板 ID。
 *     version: 版本号；为空时取最新版本。
 *
 * Returns:
 *     模板记录；不存在时为 null。
 */
export function getMsTemplateVersion(templateId, version) {
  const all = listMsTemplates().filter((item) => item.template_id === templateId);
  if (!all.length) {
    return null;
  }
  if (!version) {
    return all[0];
  }
  return all.find((item) => item.template_version === version) || null;
}

/**
 * 列出某个模板的全部版本，最新的在前。
 *
 * Args:
 *     templateId: 模板 ID。
 *
 * Returns:
 *     版本记录列表。
 */
export function listMsTemplateVersions(templateId) {
  return listMsTemplates().filter((item) => item.template_id === templateId);
}

/**
 * 保存一个版本：同一模板同一版本已存在时覆盖，否则新增并置顶。
 *
 * Args:
 *     record: 模板记录，含 template_id、template_version、name、graph。
 *
 * Returns:
 *     补全保存时间后的模板记录。
 */
export function saveMsTemplate(record) {
  const items = readAll();
  const key = versionKey(record.template_id, record.template_version);
  const saved = normalizeTemplate({
    ...record,
    template_id: String(record.template_id || "").trim(),
    template_version: String(record.template_version || "").trim() || "1.0.0",
    updated_at: new Date().toISOString(),
  });
  items[key] = saved;
  const order = Object.values(items)
    .sort((a, b) => String(b.updated_at || "").localeCompare(String(a.updated_at || "")))
    .map((item) => versionKey(item.template_id, item.template_version));
  window.localStorage.setItem(STORAGE_KEY, JSON.stringify(items));
  window.localStorage.setItem(ORDER_KEY, JSON.stringify(order));
  return saved;
}

/**
 * 删除一个模板版本。
 *
 * Args:
 *     templateId: 模板 ID。
 *     version: 版本号。
 */
export function deleteMsTemplateVersion(templateId, version) {
  const items = readAll();
  delete items[versionKey(templateId, version)];
  const order = JSON.parse(window.localStorage.getItem(ORDER_KEY) || "[]").filter(
    (key) => key !== versionKey(templateId, version)
  );
  window.localStorage.setItem(STORAGE_KEY, JSON.stringify(items));
  window.localStorage.setItem(ORDER_KEY, JSON.stringify(order));
}

/**
 * 生成演示模板：两台工站之间用 AGV 转运，带等待与人工确认。
 *
 * Args:
 *     devices: 平台设备列表，用来挑前两台可用的 API 设备。
 *
 * Returns:
 *     演示模板记录；没有可用设备时为 null。
 */
export function buildDemoTemplate(devices) {
  const usable = (devices || []).filter((device) => device.kind === "api" && device.enabled !== false);
  if (usable.length < 2) {
    return null;
  }
  const [first, second] = usable;
  const graph = {
    format: "multi-station-canvas/v1",
    nodes: [
      { id: "start", type: "start", position: { x: 0, y: 200 }, data: {} },
      {
        id: "step-1",
        type: "station",
        position: { x: 340, y: 200 },
        data: {
          deviceKey: first.key,
          deviceKind: first.kind || "api",
          deviceName: first.name,
          displayName: first.name,
          timeoutSeconds: 3600,
          onTimeout: "fail",
          description: "第一站：样品预处理",
        },
      },
      {
        id: "step-2",
        type: "agv",
        position: { x: 680, y: 200 },
        data: {
          displayName: "AGV 转运",
          agvAction: "deliver",
          owner: "source_station",
          sampleId: "S-2026-001",
          timeoutSeconds: 1800,
          onTimeout: "fail",
        },
      },
      {
        id: "step-3",
        type: "wait",
        position: { x: 1020, y: 200 },
        data: { waitSeconds: 30 },
      },
      {
        id: "step-4",
        type: "station",
        position: { x: 1360, y: 200 },
        data: {
          deviceKey: second.key,
          deviceKind: second.kind || "api",
          deviceName: second.name,
          displayName: second.name,
          timeoutSeconds: 3600,
          onTimeout: "fail",
          description: "第二站：检测分析",
        },
      },
      {
        id: "step-5",
        type: "confirm",
        position: { x: 1700, y: 200 },
        data: { title: "人工确认检测结果", description: "核对数据合格后再结束", timeoutSeconds: 1800, onTimeout: "manual" },
      },
      { id: "end", type: "end", position: { x: 2040, y: 200 }, data: {} },
    ],
    edges: [
      { id: "e-start-step-1", source: "start", target: "step-1" },
      { id: "e-step-1-step-2", source: "step-1", target: "step-2" },
      { id: "e-step-2-step-3", source: "step-2", target: "step-3" },
      { id: "e-step-3-step-4", source: "step-3", target: "step-4" },
      { id: "e-step-4-step-5", source: "step-4", target: "step-5" },
      { id: "e-step-5-end", source: "step-5", target: "end" },
    ],
  };
  return {
    template_id: "multi-station-demo",
    template_version: "1.0.0",
    name: "多工站联调演示",
    remark: "示例：两台工站之间由 AGV 转运，中途等待并人工确认",
    group_id: "",
    graph,
    subgraphs: {},
    updated_at: new Date().toISOString(),
  };
}

/**
 * 读出原始的全部模板版本。
 *
 * Returns:
 *     以"模板ID@版本"为键的模板记录映射。
 */
function readAll() {
  try {
    return JSON.parse(window.localStorage.getItem(STORAGE_KEY) || "{}");
  } catch (error) {
    return {};
  }
}

/**
 * 拼出版本的存储键。
 *
 * Args:
 *     templateId: 模板 ID。
 *     version: 版本号。
 *
 * Returns:
 *     存储键。
 */
function versionKey(templateId, version) {
  return `${templateId}@${version}`;
}

/**
 * 补全模板记录里缺省的字段。
 *
 * Args:
 *     record: 模板记录。
 *
 * Returns:
 *     补全后的模板记录。
 */
function normalizeTemplate(record) {
  return {
    ...record,
    name: record.name || record.template_id,
    remark: record.remark || "",
    // 这个流程属于哪个工站群；为空表示没选工站群，只做演示编排
    group_id: record.group_id || "",
    graph: record.graph || { nodes: [], edges: [] },
    subgraphs: record.subgraphs || {},
    updated_at: record.updated_at || "",
  };
}

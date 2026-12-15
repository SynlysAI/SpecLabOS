import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Alert, Button, Empty, Modal, Spin, Tag, message } from "antd";
import {
  ApartmentOutlined,
  ArrowLeftOutlined,
  CheckCircleOutlined,
  ClusterOutlined,
  CompressOutlined,
  PlayCircleOutlined,
  RobotOutlined,
  SaveOutlined,
  StopOutlined,
  SwapOutlined,
} from "@ant-design/icons";
import AgentComposeDrawer from "../components/canvasAgent/AgentComposeDrawer";
import CanvasEditor from "../components/canvasKit/CanvasEditor";
import CanvasNode from "../components/canvasKit/CanvasNode";
import CanvasShell from "../components/canvasKit/CanvasShell";
import NodePalette from "../components/canvasKit/NodePalette";
import SaveTemplateDialog from "../components/canvasKit/SaveTemplateDialog";
import * as kit from "../components/canvasKit/graphRules";
import { DEVICE_NODE_TYPES, buildDeviceNodeMeta } from "../components/deviceCanvas/deviceCanvasRegistry";
import { buildPaletteGroups } from "../components/deviceCanvas/deviceCanvasNodes";
import { createDeviceCanvasModel, localValidate } from "../components/deviceCanvas/deviceCanvasModel";
import {
  AGV_ACTION_LOGS,
  MULTI_STATION_FORMAT,
  MS_NODE_TYPES,
  WAIT_SECONDS_DEFAULT,
  isMsActionType,
} from "../components/multiStation/msCanvasNodes";
import {
  buildMsPaletteGroups,
  createMsModel,
  effectiveAgvEndpoints,
  validateMsGraph,
} from "../components/multiStation/msCanvasModel";
import { buildMsNodeMeta } from "../components/multiStation/msRegistry";
import StationGroupPicker from "../components/multiStation/StationGroupPicker";
import {
  AGV_TERMINAL_STATUSES,
  cancelAgvTransport,
  fetchAgvTransport,
  fetchStationGroups,
  runAgvTransport,
} from "../services/agvApi";
import { fetchDeviceCatalog } from "../services/deviceCanvasApi";
import { fetchDevices } from "../services/deviceApi";
import { getMsTemplateVersion, saveMsTemplate } from "../services/multiStationStore";
import {
  fetchWorkflowTemplateDetail,
  fetchWorkflowTemplates,
} from "../services/workflowTemplateApi";
// 内核样式随内核组件引入，先于本页的样式
import "../components/deviceCanvas/device-canvas.css";
import "../components/multiStation/multi-station.css";

const TEMPLATES_ROUTE = "/multi-station";
const PALETTE_HINT =
  "点击或拖入画布添加，新节点接到链路末尾；父图按单链顺序执行。右键或双击设备工站进入子图，编排该工站内部的单设备流程。AGV 转运的起点、终点可以是设备工站或仓库。";

/** 父图节点类型到渲染组件的映射。 */
const MS_NODE_COMPONENTS = Object.fromEntries(MS_NODE_TYPES.map((type) => [type, CanvasNode]));
const DEVICE_NODE_COMPONENTS = Object.fromEntries(DEVICE_NODE_TYPES.map((type) => [type, CanvasNode]));
const MS_NODE_META = buildMsNodeMeta();

/**
 * 从接口错误里取一句可读提示。
 *
 * Args:
 *     error: axios 请求异常对象。
 *     fallback: 兜底提示。
 *
 * Returns:
 *     可读的错误文本。
 */
function errorText(error, fallback) {
  const detail = error?.response?.data?.detail;
  if (typeof detail === "string" && detail.trim()) {
    return detail;
  }
  if (detail && typeof detail === "object" && typeof detail.message === "string") {
    return detail.message;
  }
  return fallback;
}

/**
 * 取设备在平台里的接入方式。
 *
 * Args:
 *     device: 平台设备列表项。
 *
 * Returns:
 *     api 或 smartaccess。
 */
function deviceKindOf(device) {
  return String(device?.key || "").startsWith("smartaccess:") ? "smartaccess" : "api";
}

/**
 * 统计子图里的动作步骤数。
 *
 * Args:
 *     subgraph: 子图记录。
 *
 * Returns:
 *     步骤数。
 */
function subgraphStepCount(subgraph) {
  return (subgraph?.graph?.nodes || []).filter((node) => node.type === "capability" || node.type === "wait").length;
}

/**
 * 把工站群里的工站整理成节点库与表单用的设备列表。
 *
 * Args:
 *     group: 所选工站群。
 *
 * Returns:
 *     设备列表，每项含 key、name、kind、stationName 等。
 */
function groupStationDevices(group) {
  return (group?.stations || []).map((station) => ({
    key: station.device_key,
    name: station.device_name || station.name || station.device_key,
    kind: station.device_kind || "api",
    category: station.category,
    location: station.location,
    enabled: station.exists !== false,
    exists: station.exists,
    // 调度系统里登记的工站名称，下发转运时用它
    stationName: station.name,
  }));
}

/**
 * 按生效的起终点找出 AGV 节点两端工站的设备标识。
 *
 * Args:
 *     node: AGV 节点。
 *     order: 按执行顺序排列的动作节点列表。
 *     needSource: 是否需要起点。
 *     needTarget: 是否需要终点。
 *
 * Returns:
 *     含 sourceStation 与 targetStation 的对象。
 */
function agvStations(node, order, needSource, needTarget) {
  const endpoints = effectiveAgvEndpoints(node, order);
  const byId = new Map(order.map((item) => [item.id, item]));
  return {
    sourceStation: needSource ? byId.get(endpoints.sourceStationId)?.data?.deviceKey || "" : "",
    targetStation: needTarget ? byId.get(endpoints.targetStationId)?.data?.deviceKey || "" : "",
  };
}

/**
 * 多工站调度画布页：父图编排设备工站、AGV 转运与流程控制，设备工站可下钻进入单设备子图。
 *
 * Returns:
 *     全屏画板。
 */
export default function MultiStationCanvasPage() {
  const params = useParams();
  const navigate = useNavigate();
  const templateIdParam = params.templateId || "new";
  const versionParam = params.version || "";
  const mode = params.mode || "view";
  const isCreating = templateIdParam === "new";
  const editable = isCreating || mode === "edit";

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [title, setTitle] = useState("新建多工站流程");
  const [devices, setDevices] = useState([]);
  // 工站群：后端配置的调度系统、工站与小车；新建流程时先选一个
  const [stationGroups, setStationGroups] = useState([]);
  const [groupId, setGroupId] = useState("");
  const [groupPickerOpen, setGroupPickerOpen] = useState(false);
  // 选工站群弹窗里的临时选中项：undefined 表示还没选，空串表示选了「暂不选择」
  const [groupPicked, setGroupPicked] = useState(undefined);
  // AGV 节点真实下发后的转运进度，一次只跟踪一个节点
  const [live, setLive] = useState(null);
  const liveTimerRef = useRef(null);
  const [graph, setGraph] = useState(null);
  const [subgraphs, setSubgraphs] = useState({});
  const [catalogs, setCatalogs] = useState({});
  const [view, setView] = useState({ level: "root", nodeId: "" });
  const [menu, setMenu] = useState(null);
  const [saveOpen, setSaveOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  // Agent 编排抽屉：父图与子图各有一套对话
  const [agentOpen, setAgentOpen] = useState(false);
  // 模拟演练状态
  const [running, setRunning] = useState(false);
  const [runStates, setRunStates] = useState({});
  const [runLogs, setRunLogs] = useState([]);
  const [confirmAwait, setConfirmAwait] = useState(null);
  const runTokenRef = useRef(0);
  const confirmResolverRef = useRef(null);
  const logBoxRef = useRef(null);
  const editorRef = useRef(null);
  const rootGraphRef = useRef(null);
  rootGraphRef.current = graph;

  // 演练日志有新内容时自动滚到底部
  useEffect(() => {
    const box = logBoxRef.current;
    if (box) {
      box.scrollTop = box.scrollHeight;
    }
  }, [runLogs, confirmAwait]);

  useEffect(() => {
    let cancelled = false;
    fetchDevices({ includeSmartAccess: true })
      .then((items) => {
        if (!cancelled) {
          setDevices(Array.isArray(items) ? items : []);
        }
      })
      .catch((error) => {
        if (!cancelled) {
          setLoadError(errorText(error, "设备列表加载失败"));
        }
      });
    // 工站群读不到不算致命：没有工站群时仍可做演示编排
    fetchStationGroups()
      .then((items) => {
        if (cancelled) {
          return;
        }
        const groups = Array.isArray(items) ? items : [];
        setStationGroups(groups);
        if (isCreating && groups.length) {
          setGroupPickerOpen(true);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setStationGroups([]);
        }
      });
    if (isCreating) {
      setGraph({ format: MULTI_STATION_FORMAT, nodes: [], edges: [] });
      setLoading(false);
    } else {
      const record = getMsTemplateVersion(templateIdParam, versionParam);
      if (!record) {
        setLoadError("多工站流程不存在，请回到列表重新选择");
      } else {
        setTitle(record.name || record.template_id);
        setGroupId(record.group_id || "");
        setGraph(record.graph || { format: MULTI_STATION_FORMAT, nodes: [], edges: [] });
        setSubgraphs(record.subgraphs || {});
      }
      setLoading(false);
    }
    // 离开页面时停掉转运进度轮询
    return () => {
      cancelled = true;
      if (liveTimerRef.current) {
        clearTimeout(liveTimerRef.current);
        liveTimerRef.current = null;
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isCreating, templateIdParam, versionParam]);

  // 父图变化或进入子图后，为还没读过能力目录的 API 设备工站补读目录，供子图编排与校验使用
  const catalogRequestsRef = useRef(new Set());
  useEffect(() => {
    (graph?.nodes || []).forEach((node) => {
      if (node.type !== "station" || node.data?.deviceKind === "smartaccess") {
        return;
      }
      const deviceKey = node.data?.deviceKey;
      if (!deviceKey || catalogs[deviceKey] || catalogRequestsRef.current.has(deviceKey)) {
        return;
      }
      catalogRequestsRef.current.add(deviceKey);
      fetchDeviceCatalog(deviceKey)
        .then((catalog) => {
          setCatalogs((prev) => ({ ...prev, [deviceKey]: catalog }));
        })
        .catch(() => {
          catalogRequestsRef.current.delete(deviceKey);
          setCatalogs((prev) => ({ ...prev, [deviceKey]: { unavailable: true } }));
        });
    });
  }, [graph, catalogs, view]);

  const deviceMap = useMemo(
    () => Object.fromEntries(devices.map((device) => [device.key, device])),
    [devices]
  );
  const group = useMemo(
    () => stationGroups.find((item) => item.group_id === groupId) || null,
    [stationGroups, groupId]
  );
  // 校验工站的范围：选了工站群时工站必须在群里，否则按平台里的设备清单
  const stationScope = group
    ? Object.fromEntries((group.stations || []).map((station) => [station.device_key, station]))
    : deviceMap;
  const scopeOptions = useMemo(() => ({ groupMode: Boolean(group) }), [group]);

  const rootIssues = useMemo(
    () =>
      graph && view.level === "root"
        ? validateMsGraph(graph.nodes, graph.edges, stationScope, scopeOptions)
        : [],
    [graph, stationScope, scopeOptions, view.level]
  );
  const subIssues = useMemo(() => {
    if (view.level !== "sub") {
      return [];
    }
    const node = graph?.nodes?.find((item) => item.id === view.nodeId);
    const subgraph = subgraphs[view.nodeId];
    const catalog = node?.data?.deviceKey ? catalogs[node.data.deviceKey] : null;
    if (!subgraph?.graph || !catalog || catalog.unavailable) {
      return [];
    }
    return localValidate(subgraph.graph.nodes, subgraph.graph.edges, catalog);
  }, [graph, subgraphs, catalogs, view]);

  const allIssues = useMemo(() => {
    if (!graph) {
      return [];
    }
    const base = validateMsGraph(graph.nodes, graph.edges, stationScope, scopeOptions);
    (graph.nodes || []).forEach((node) => {
      if (node.type !== "station") {
        return;
      }
      const subgraph = subgraphs[node.id];
      const catalog = node.data?.deviceKey ? catalogs[node.data.deviceKey] : null;
      if (!subgraph?.graph || !catalog || catalog.unavailable) {
        return;
      }
      localValidate(subgraph.graph.nodes, subgraph.graph.edges, catalog).forEach((issue) => {
        base.push({
          node_id: node.id,
          field: issue.field,
          message: `子流程 ${issue.node_id}：${issue.message}`,
        });
      });
    });
    return base;
  }, [graph, stationScope, scopeOptions, subgraphs, catalogs]);

  const stationCount = useMemo(
    () => (graph?.nodes || []).filter((node) => node.type === "station").length,
    [graph]
  );
  const agvCount = useMemo(
    () => (graph?.nodes || []).filter((node) => node.type === "agv").length,
    [graph]
  );
  const warehouseCount = useMemo(
    () => (graph?.nodes || []).filter((node) => node.type === "warehouse").length,
    [graph]
  );

  /**
   * 更新某个设备工站的子图记录。
   *
   * Args:
   *     nodeId: 工站节点 ID。
   *     patch: 子图记录的增量。
   */
  function patchSubgraph(nodeId, patch) {
    setSubgraphs((prev) => ({ ...prev, [nodeId]: { ...(prev[nodeId] || {}), ...patch } }));
  }

  /** 返回父图。 */
  function backToRoot() {
    setView({ level: "root", nodeId: "" });
    setMenu(null);
  }

  /**
   * 进入某个设备工站的子图。
   *
   * Args:
   *     nodeId: 工站节点 ID。
   */
  function enterSubgraph(nodeId) {
    const node = rootGraphRef.current?.nodes?.find((item) => item.id === nodeId);
    if (!node || node.type !== "station") {
      return;
    }
    if (!node.data?.deviceKey) {
      message.warning("请先为这个工站选择设备");
      setView({ level: "root", nodeId: "" });
      editorRef.current?.focusNode(nodeId);
      return;
    }
    setMenu(null);
    setView({ level: "sub", nodeId });
  }

  /**
   * 打开导入弹窗：把该设备已保存的单设备模板导入为这个工站的子图。
   *
   * Args:
   *     nodeId: 工站节点 ID。
   */
  function openImport(nodeId) {
    setMenu(null);
    setImportFor(nodeId);
  }

  /**
   * 清空某个工站的子图。
   *
   * Args:
   *     nodeId: 工站节点 ID。
   */
  function clearSubgraph(nodeId) {
    setMenu(null);
    setSubgraphs((prev) => {
      const next = { ...prev };
      delete next[nodeId];
      return next;
    });
  }

  const [importFor, setImportFor] = useState("");
  const [importItems, setImportItems] = useState([]);
  const [importLoading, setImportLoading] = useState(false);
  const [importSelected, setImportSelected] = useState("");
  const importNode = useMemo(
    () => graph?.nodes?.find((item) => item.id === importFor) || null,
    [graph, importFor]
  );

  useEffect(() => {
    if (!importFor || !importNode) {
      return undefined;
    }
    let cancelled = false;
    setImportLoading(true);
    setImportSelected("");
    fetchWorkflowTemplates()
      .then((items) => {
        if (cancelled) {
          return;
        }
        const deviceKey = importNode.data.deviceKey || "";
        const matched = (items || []).filter((item) => {
          if (importNode.data.deviceKind === "smartaccess") {
            const deviceId = deviceKey.replace(/^smartaccess:/, "");
            return item.access_type === "smartaccess" && item.source_device_id === deviceId;
          }
          return item.access_type !== "smartaccess" && item.device_key === deviceKey;
        });
        setImportItems(matched);
      })
      .catch((error) => {
        if (!cancelled) {
          message.error(errorText(error, "模板列表加载失败"));
        }
      })
      .finally(() => {
        if (!cancelled) {
          setImportLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [importFor, importNode]);

  /**
   * 确认导入：读取模板详情，API 设备把画布布局作为独立子图副本，SmartAccess 设备保存模板引用。
   */
  async function handleImport() {
    const item = importItems.find((entry) => `${entry.template_id}@${entry.template_version}` === importSelected);
    if (!item) {
      return;
    }
    try {
      const detail = await fetchWorkflowTemplateDetail(item.template_id, item.template_version);
      if (importNode.data.deviceKind === "smartaccess") {
        patchSubgraph(importFor, {
          deviceKey: importNode.data.deviceKey,
          deviceKind: "smartaccess",
          templateId: item.template_id,
          templateVersion: item.template_version,
          name: item.name || item.template_id,
          workflow: detail?.workflow || null,
        });
      } else {
        patchSubgraph(importFor, {
          deviceKey: importNode.data.deviceKey,
          deviceKind: "api",
          templateId: item.template_id,
          templateVersion: item.template_version,
          name: item.name || item.template_id,
          graph:
            detail?.layout && Array.isArray(detail.layout.nodes)
              ? detail.layout
              : { format: "device-canvas/v1", nodes: [], edges: [] },
        });
      }
      message.success(`已导入 ${item.template_id}@${item.template_version}`);
      setImportFor("");
    } catch (error) {
      message.error(errorText(error, "模板详情加载失败"));
    }
  }

  /** 停止模拟演练并清空运行态。 */
  function stopDryRun() {
    runTokenRef.current += 1;
    confirmResolverRef.current = null;
    setRunning(false);
    setConfirmAwait(null);
    setRunStates({});
  }

  /** 取消编辑，回到列表。 */
  function handleCancel() {
    stopDryRun();
    navigate(TEMPLATES_ROUTE);
  }

  /** 轮询转运进度，直到转运到终态。 */
  function scheduleLivePoll(transportId, delay = 2000) {
    if (liveTimerRef.current) {
      clearTimeout(liveTimerRef.current);
    }
    liveTimerRef.current = setTimeout(async () => {
      try {
        const next = await fetchAgvTransport(transportId);
        setLive((prev) => (prev && prev.transport_id === transportId ? { ...prev, ...next } : prev));
        if (!AGV_TERMINAL_STATUSES.includes(next.status)) {
          scheduleLivePoll(transportId);
        }
      } catch (error) {
        // 查询失败不打断，拉长间隔再试
        scheduleLivePoll(transportId, 5000);
      }
    }, delay);
  }

  /**
   * 把一个 AGV 节点真实下发给调度系统，并在节点上跟踪转运进度（联调用）。
   *
   * Args:
   *     nodeId: AGV 节点 ID。
   */
  async function handleStartLive(nodeId) {
    // 节点表单拿到的是画布上下文里的函数，父图要用 ref 读最新的，避免拿到旧的闭包
    const currentGraph = rootGraphRef.current;
    const node = currentGraph?.nodes?.find((item) => item.id === nodeId);
    if (!node) {
      message.warning("找不到这个 AGV 节点");
      return;
    }
    if (!group) {
      message.warning("请先选择工站群");
      return;
    }
    const data = node.data || {};
    const action = data.agvAction || "deliver";
    const { order } = kit.chainOrder(currentGraph.nodes, currentGraph.edges, isMsActionType);
    const stations = agvStations(node, order, action !== "dropoff", action !== "pickup");
    setLive({ nodeId, transport_id: "", status: "PENDING", events: [], warnings: [] });
    try {
      const transport = await runAgvTransport({
        group_id: group.group_id,
        source_station: stations.sourceStation,
        target_station: stations.targetStation,
        action,
        owner: data.owner || "source_station",
        sample_id: data.sampleId || "",
        carrier_id: data.carrierId || "",
        timeout_seconds: data.timeoutSeconds || undefined,
        vendor_params: data.vendorParams || {},
        ref: { node_id: nodeId, template_id: templateIdParam },
      });
      setLive({ nodeId, ...transport });
      if (!AGV_TERMINAL_STATUSES.includes(transport.status)) {
        scheduleLivePoll(transport.transport_id);
      }
    } catch (error) {
      setLive(null);
      message.error(errorText(error, "下发失败"));
    }
  }

  /** 取消正在跟踪的那次转运。 */
  async function handleCancelLive() {
    if (!live?.transport_id) {
      return;
    }
    try {
      const next = await cancelAgvTransport(live.transport_id);
      setLive((prev) => ({ ...prev, ...next }));
      if (!AGV_TERMINAL_STATUSES.includes(next.status)) {
        scheduleLivePoll(next.transport_id);
      }
    } catch (error) {
      message.error(errorText(error, "取消失败"));
    }
  }

  /**
   * 确认所选的工站群：换了群之后，不在群里的工站会被校验标出来。
   */
  function handleConfirmGroup() {
    setGroupPickerOpen(false);
    setGroupId(groupPicked || "");
    setGroupPicked(undefined);
  }

  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const logLine = useCallback((text, level = "info") => {
    const time = new Date().toLocaleTimeString("zh-CN", { hour12: false });
    setRunLogs((prev) => [...prev, { time, text, level }]);
  }, []);

  /**
   * 模拟演练：按父图顺序高亮各节点并输出演练日志，不调用任何设备或 AGV 接口。
   */
  async function handleDryRun() {
    if (running) {
      stopDryRun();
      logLine("演练已中止", "warn");
      return;
    }
    const { order, error } = kit.chainOrder(graph?.nodes || [], graph?.edges || [], isMsActionType);
    if (error) {
      message.warning(error.message);
      return;
    }
    const token = ++runTokenRef.current;
    const isCancelled = () => runTokenRef.current !== token;
    setRunning(true);
    setRunStates({});
    setRunLogs([]);
    setConfirmAwait(null);
    const stationName = (nodeId) => {
      const station = order.find((item) => item.id === nodeId);
      return station ? station.data?.displayName || nodeId : nodeId;
    };
    logLine(`演练开始，共 ${order.length} 个节点`);
    for (const node of order) {
      if (isCancelled()) {
        return;
      }
      const data = node.data || {};
      setRunStates((prev) => ({ ...prev, [node.id]: "running" }));
      if (node.type === "station") {
        const steps = subgraphStepCount(subgraphs[node.id]);
        logLine(
          steps
            ? `进入工站「${data.displayName || node.id}」，执行子流程 ${steps} 步`
            : `工站「${data.displayName || node.id}」未配置子流程，跳过设备执行`,
          steps ? "info" : "warn"
        );
        await sleep(steps ? 2200 : 800);
      } else if (node.type === "agv") {
        const endpoints = effectiveAgvEndpoints(node, order);
        const actionLog = AGV_ACTION_LOGS[data.agvAction] || "转运";
        logLine(
          data.agvAction === "return_home"
            ? "AGV 返回待命点"
            : `AGV 从「${stationName(endpoints.sourceStationId)}」取料，送往「${stationName(endpoints.targetStationId)}」（${actionLog}）`
        );
        await sleep(2500);
      } else if (node.type === "warehouse") {
        // 仓库只作为转运的起点或终点，出入库接口后续对接
        logLine(`仓库「${data.displayName || node.id}」：小车在此取物料或送物料（出入库接口后续对接）`, "warn");
        await sleep(800);
      } else if (node.type === "wait") {
        setRunStates((prev) => ({ ...prev, [node.id]: "waiting" }));
        logLine(`等待 ${data.waitSeconds ?? WAIT_SECONDS_DEFAULT} 秒`);
        await sleep(Math.min(Number(data.waitSeconds || WAIT_SECONDS_DEFAULT) * 1000, 3000));
      } else if (node.type === "confirm") {
        setRunStates((prev) => ({ ...prev, [node.id]: "waiting" }));
        logLine(`等待人工确认：${data.title || node.id}`, "warn");
        setConfirmAwait(node.id);
        const confirmed = new Promise((resolve) => {
          confirmResolverRef.current = resolve;
        });
        await Promise.race([confirmed, sleep(data.autoContinue ? 8000 : 600000)]);
        confirmResolverRef.current = null;
        if (isCancelled()) {
          return;
        }
        setConfirmAwait(null);
        logLine("已确认，继续执行", "ok");
      }
      if (isCancelled()) {
        return;
      }
      setRunStates((prev) => ({ ...prev, [node.id]: "done" }));
    }
    if (isCancelled()) {
      return;
    }
    logLine("演练结束：全部节点按顺序执行完成", "ok");
    setRunning(false);
  }

  /** 点「保存」：先校验，通过后才弹出保存窗口。 */
  async function handleSaveClick() {
    if (allIssues.length > 0) {
      message.warning("请先处理画布上标红的问题");
      const target = allIssues.find((issue) => issue.node_id);
      if (target) {
        backToRoot();
        editorRef.current?.focusNode(target.node_id);
      }
      return;
    }
    setSaveOpen(true);
  }

  /**
   * 保存为新模板或新版本，成功后跳到该版本的编辑地址。
   *
   * Args:
   *     values: 保存窗口的表单值。
   */
  function handleSave(values) {
    setSaving(true);
    try {
      const saved = saveMsTemplate({
        template_id: values.template_id.trim(),
        template_version: values.template_version.trim(),
        name: values.name.trim(),
        remark: values.remark?.trim() || "",
        group_id: groupId,
        graph,
        subgraphs,
      });
      message.success(`已保存 ${saved.template_id}@${saved.template_version}`);
      setSaveOpen(false);
      navigate(
        `/multi-station-canvas/${encodeURIComponent(saved.template_id)}/${encodeURIComponent(saved.template_version)}/edit`,
        { replace: true }
      );
    } finally {
      setSaving(false);
    }
  }

  const msModel = useMemo(() => createMsModel(), []);
  // 节点库与工站表单里的设备：选了工站群就是群里的工站，否则是平台里的全部设备
  const paletteDevices = useMemo(
    () =>
      group
        ? groupStationDevices(group)
        : devices.map((device) => ({ ...device, kind: deviceKindOf(device) })),
    [group, devices]
  );
  const msPaletteGroups = useMemo(
    () => buildMsPaletteGroups(paletteDevices, group),
    [paletteDevices, group]
  );
  const inSubgraph = view.level === "sub";
  const stationNode = inSubgraph ? graph?.nodes?.find((item) => item.id === view.nodeId) : null;
  const stationDeviceKey = stationNode?.data?.deviceKey || "";
  const stationCatalog = catalogs[stationDeviceKey];
  const deviceNodeMeta = useMemo(
    () => (stationCatalog && !stationCatalog.unavailable ? buildDeviceNodeMeta(stationCatalog) : null),
    [stationCatalog]
  );
  const deviceModel = useMemo(
    () => (stationDeviceKey ? createDeviceCanvasModel(stationDeviceKey) : null),
    [stationDeviceKey]
  );
  const devicePaletteGroups = useMemo(
    () => (deviceNodeMeta && stationCatalog && !stationCatalog.unavailable ? buildPaletteGroups(stationCatalog) : []),
    [deviceNodeMeta, stationCatalog]
  );
  const currentSubgraph = inSubgraph ? subgraphs[view.nodeId] : null;

  // Agent 编排在父图与子图里的上下文：父图给工站群与工站，子图给设备能力目录
  const agentInSubgraph = inSubgraph && stationNode?.data?.deviceKind !== "smartaccess" && Boolean(stationCatalog && !stationCatalog.unavailable);
  const agentContext = useMemo(
    () =>
      inSubgraph
        ? { device_key: stationDeviceKey, catalog: stationCatalog }
        : { group, devices: paletteDevices },
    [inSubgraph, stationDeviceKey, stationCatalog, group, paletteDevices]
  );

  /**
   * 把 Agent 生成的画布铺到当前画布上；父图里换了设备的工站会丢掉原来的子流程。
   *
   * Args:
   *     next: 生成的画布 JSON。
   */
  function applyAgentGraph(next) {
    if (inSubgraph) {
      editorRef.current?.loadGraph(next);
      return;
    }
    const previous = rootGraphRef.current;
    const previousById = new Map((previous?.nodes || []).map((node) => [node.id, node]));
    setSubgraphs((current) => {
      const kept = {};
      (next.nodes || []).forEach((node) => {
        const subgraph = current[node.id];
        const sameDevice =
          node.type === "station" &&
          previousById.get(node.id)?.data?.deviceKey === node.data?.deviceKey &&
          node.data?.deviceKey;
        if (subgraph && sameDevice) {
          kept[node.id] = subgraph;
        }
      });
      return kept;
    });
    editorRef.current?.loadGraph(next);
  }

  const rootContextValue = useMemo(
    () => ({
      msDevices: paletteDevices.map((device) => ({
        key: device.key,
        name: device.name,
        kind: device.kind || deviceKindOf(device),
        category: device.category,
        location: device.location,
        enabled: device.enabled,
        exists: device.exists,
        stationName: device.stationName,
      })),
      msGroup: group,
      msLive: live,
      nodeRunStates: runStates,
      getSubgraph: (nodeId) => subgraphs[nodeId],
      enterSubgraph,
      importTemplateIntoSubgraph: openImport,
      clearSubgraph,
      startLiveTransport: handleStartLive,
      cancelLiveTransport: handleCancelLive,
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [paletteDevices, group, live, runStates, subgraphs]
  );
  const subContextValue = useMemo(
    () => ({ catalog: stationCatalog, deviceKey: stationDeviceKey, getNodeMeta: (type) => deviceNodeMeta?.[type] }),
    [stationCatalog, stationDeviceKey, deviceNodeMeta]
  );

  const editorKey = `${templateIdParam}:${versionParam}:${view.level}:${view.nodeId}`;
  const badge = isCreating ? (
    <span className="sa-canvas-header__badge is-draft">未保存</span>
  ) : (
    <span
      className="sa-canvas-header__badge"
      title={`${templateIdParam}@${versionParam}`}
    >
      {templateIdParam}@{versionParam}
    </span>
  );

  /**
   * 处理节点右键菜单。
   *
   * Args:
   *     event: 鼠标事件。
   *     node: 被右键的节点。
   */
  function handleNodeContextMenu(event, node) {
    event.preventDefault();
    if (!isMsActionType(node.type) && node.type !== "start" && node.type !== "end") {
      return;
    }
    setMenu({ x: event.clientX, y: event.clientY, nodeId: node.id, nodeType: node.type });
  }

  const crumb = inSubgraph ? (
    <span className="ms-crumb">
      <span className="ms-crumb__link" onClick={backToRoot}>工作流中心 / 多工站调度 / {title}</span>
      <span className="ms-crumb__sep">/</span>
      <span>工站：{stationNode?.data?.displayName || view.nodeId}</span>
    </span>
  ) : (
    "工作流中心 / 多工站调度"
  );

  const structureIssue = allIssues.find((issue) => !issue.field) || null;
  const visibleIssues = inSubgraph ? subIssues : allIssues;
  const validationText = structureIssue
    ? structureIssue.message
    : visibleIssues.length
      ? `${visibleIssues.length} 个配置问题，点此定位到问题节点`
      : "链路完整，点「校验」检查各工站与 AGV 配置";
  const validation =
    editable && graph
      ? {
          status: visibleIssues.length ? "issues" : "pending",
          text: validationText,
          onClick: () => {
            if (inSubgraph && visibleIssues.length) {
              return;
            }
            const target = allIssues.find((issue) => issue.node_id);
            if (target) {
              backToRoot();
              editorRef.current?.focusNode(target.node_id);
            }
          },
        }
      : null;

  const toolbar = (
    <>
      {editable && !running && (inSubgraph ? agentInSubgraph : true) && (
        <Button icon={<RobotOutlined />} onClick={() => setAgentOpen(true)}>
          Agent 编排
        </Button>
      )}
      {editable && !inSubgraph && (
        <Button
          icon={<ClusterOutlined />}
          onClick={() => {
            setGroupPicked(groupId || undefined);
            setGroupPickerOpen(true);
          }}
        >
          {group ? "更换工站群" : "选择工站群"}
        </Button>
      )}
      {editable && (
        <Button icon={<ApartmentOutlined />} onClick={() => editorRef.current?.autoLayout()}>
          自动布局
        </Button>
      )}
      <Button icon={<CompressOutlined />} onClick={() => editorRef.current?.fitView({ padding: 0.25, duration: 300 })}>
        适配画布
      </Button>
      {!inSubgraph && graph && (
        <Button
          type={running ? "default" : "primary"}
          ghost={running}
          danger={running}
          icon={running ? <StopOutlined /> : <PlayCircleOutlined />}
          onClick={handleDryRun}
        >
          {running ? "停止演练" : "模拟演练"}
        </Button>
      )}
      {editable && <Button onClick={handleCancel}>取消</Button>}
      {editable && (
        <Button type="primary" icon={<SaveOutlined />} onClick={handleSaveClick}>
          保存
        </Button>
      )}
    </>
  );

  const groupAlert =
    !inSubgraph && editable && stationGroups.length === 0 ? (
      <Alert
        type="warning"
        showIcon
        className="dc-canvas-alert"
        message="后端还没有配置工站群：现在只能做演示编排与模拟演练，不能把 AGV 转运真实下发给调度系统。配置方法见 config/station_groups.example.yaml。"
      />
    ) : null;
  const alert =
    groupAlert ||
    (inSubgraph && stationNode?.data?.deviceKind === "smartaccess" ? (
    <Alert
      type="info"
      showIcon
      className="dc-canvas-alert"
      message="SmartAccess 工站的子流程引用站端发布的模板，在这里只读查看；点「更换模板」可以重新选择。"
    />
  ) : inSubgraph && stationCatalog?.unavailable ? (
    <Alert
      type="warning"
      showIcon
      className="dc-canvas-alert"
      message="设备信息暂不可用，无法编排子流程；请确认设备在线后重试。"
    />
  ) : null);

  const palette = !editable
    ? null
    : inSubgraph
      ? devicePaletteGroups.length && stationNode?.data?.deviceKind !== "smartaccess"
        ? (
            <NodePalette
              groups={devicePaletteGroups}
              hint="这里是该工站内部的单设备流程，编排方式与单设备工作流画板一致；参数可引用本工站内靠前的步骤。"
              onAdd={(item) => editorRef.current?.addNode(item.type, undefined, item.data)}
              onDragStart={(event, item) => {
                event.dataTransfer.setData(
                  "application/speclabos-canvas-node",
                  JSON.stringify({ type: item.type, data: item.data })
                );
                event.dataTransfer.effectAllowed = "move";
              }}
            />
          )
        : null
      : (
          <NodePalette
            groups={msPaletteGroups}
            hint={PALETTE_HINT}
            onAdd={(item) => editorRef.current?.addNode(item.type, undefined, item.data)}
            onDragStart={(event, item) => {
              event.dataTransfer.setData(
                "application/speclabos-canvas-node",
                JSON.stringify({ type: item.type, data: item.data })
              );
              event.dataTransfer.effectAllowed = "move";
            }}
          />
        );

  let canvasContent;
  if (inSubgraph) {
    if (stationNode?.data?.deviceKind === "smartaccess") {
      const steps = currentSubgraph?.workflow?.steps || [];
      canvasContent = (
        <div className="ms-subpanel">
          <div className="ms-subpanel__card">
            <div className="ms-subpanel__title">
              {currentSubgraph?.name || "未引用模板"}
              {currentSubgraph?.templateId ? (
                <Tag color="blue" className="ms-subpanel__tag">
                  {currentSubgraph.templateId}@{currentSubgraph.templateVersion}
                </Tag>
              ) : null}
            </div>
            {steps.length ? (
              <ol className="ms-subpanel__steps">
                {steps.map((step) => (
                  <li key={step.id || step.step_id}>
                    {step.display_name || step.name || step.id || step.step_id}
                    <span className="ms-subpanel__meta">{step.action || step.action_key}</span>
                  </li>
                ))}
              </ol>
            ) : (
              <Empty description="还没有引用模板，导入该设备已发布的单设备模板" />
            )}
            <div className="ms-subpanel__actions">
              <Button type="primary" icon={<SwapOutlined />} disabled={!editable} onClick={() => openImport(view.nodeId)}>
                {currentSubgraph ? "更换模板" : "导入模板"}
              </Button>
              <Button icon={<ArrowLeftOutlined />} onClick={backToRoot}>
                返回父图
              </Button>
            </div>
          </div>
        </div>
      );
    } else if (stationCatalog && !stationCatalog.unavailable && deviceModel) {
      canvasContent = (
        <CanvasEditor
          key={editorKey}
          ref={editorRef}
          nodeTypes={DEVICE_NODE_COMPONENTS}
          nodeMeta={deviceNodeMeta}
          model={deviceModel}
          initialGraph={currentSubgraph?.graph?.nodes?.length ? currentSubgraph.graph : null}
          readOnly={!editable}
          contextValue={subContextValue}
          issues={subIssues}
          onChange={(next) => patchSubgraph(view.nodeId, { graph: next, deviceKey: stationDeviceKey, deviceKind: "api" })}
        />
      );
    } else {
      canvasContent = (
        <div className="sa-canvas-center">
          <Spin />
        </div>
      );
    }
  } else {
    canvasContent = (
      <CanvasEditor
        key={editorKey}
        ref={editorRef}
        nodeTypes={MS_NODE_COMPONENTS}
        nodeMeta={MS_NODE_META}
        model={msModel}
        initialGraph={graph?.nodes?.length ? graph : null}
        readOnly={!editable || running}
        contextValue={rootContextValue}
        issues={rootIssues}
        onChange={setGraph}
        onNodeContextMenu={handleNodeContextMenu}
        onNodeDoubleClick={(_event, node) => {
          if (node.type === "station") {
            enterSubgraph(node.id);
          }
        }}
        onPaneClick={() => setMenu(null)}
      />
    );
  }

  const menuNode = menu ? graph?.nodes?.find((item) => item.id === menu.nodeId) : null;

  return (
    <CanvasShell
      onBack={inSubgraph ? backToRoot : handleCancel}
      crumb={crumb}
      badge={badge}
      title={title}
      meta={
        inSubgraph
          ? `设备：${stationNode?.data?.deviceName || stationDeviceKey}`
          : `${group ? `工站群：${group.name}` : "未选工站群（演示编排）"} · ${stationCount} 个工站${
              warehouseCount ? ` · ${warehouseCount} 个仓库` : ""
            } · ${agvCount} 次 AGV 转运`
      }
      toolbar={toolbar}
      alert={alert}
      palette={palette}
      validation={validation}
    >
      {loading ? (
        <div className="sa-canvas-center">
          <Spin />
        </div>
      ) : loadError ? (
        <Alert type="error" showIcon message={loadError} />
      ) : (
        canvasContent
      )}

      {menu && menuNode ? (
        <>
          <div className="ms-context-mask" onClick={() => setMenu(null)} />
          <div
            className="ms-context-menu"
            style={{ left: menu.x, top: menu.y }}
            onClick={() => setMenu(null)}
          >
            {menuNode.type === "station" ? (
              <>
                <button type="button" onClick={() => enterSubgraph(menuNode.id)}>
                  进入子图编辑
                </button>
                <button type="button" onClick={() => openImport(menuNode.id)}>
                  导入该设备的单设备模板
                </button>
                <button
                  type="button"
                  disabled={!subgraphs[menuNode.id]}
                  onClick={() => clearSubgraph(menuNode.id)}
                >
                  清空子流程
                </button>
              </>
            ) : null}
            <button
              type="button"
              disabled={!editable || running}
              onClick={() => {
                editorRef.current?.removeNode(menuNode.id);
                clearSubgraph(menuNode.id);
              }}
            >
              删除节点
            </button>
          </div>
        </>
      ) : null}

      {runLogs.length > 0 || running ? (
        <div className="ms-runpanel">
          <div className="ms-runpanel__head">
            <span className="ms-log__title">
              模拟演练
              {running ? <Tag color="processing">进行中</Tag> : <Tag>已结束</Tag>}
            </span>
            <div className="ms-runpanel__actions">
              {confirmAwait ? (
                <Button
                  type="primary"
                  size="small"
                  icon={<CheckCircleOutlined />}
                  onClick={() => {
                    confirmResolverRef.current?.();
                  }}
                >
                  确认继续
                </Button>
              ) : null}
              <Button
                size="small"
                type="text"
                onClick={() => {
                  if (running) {
                    stopDryRun();
                    logLine("演练已中止", "warn");
                  } else {
                    setRunLogs([]);
                    setRunStates({});
                  }
                }}
              >
                {running ? "停止" : "关闭"}
              </Button>
            </div>
          </div>
          <div className="ms-log" ref={logBoxRef}>
            {runLogs.map((entry, index) => (
              <div key={index} className={`ms-log__line ms-log__line--${entry.level}`}>
                <span className="ms-log__time">{entry.time}</span>
                <span>{entry.text}</span>
              </div>
            ))}
            {confirmAwait ? (
              <div className="ms-log__line ms-log__line--warn">
                <span className="ms-log__time">--</span>
                <span>
                  流程停在「{graph?.nodes?.find((n) => n.id === confirmAwait)?.data?.title || confirmAwait}」，点「确认继续」放行
                </span>
              </div>
            ) : null}
          </div>
        </div>
      ) : null}

      <Modal
        title={`导入单设备模板${importNode ? `：${importNode.data?.deviceName || importNode.id}` : ""}`}
        open={Boolean(importFor)}
        okText="导入"
        okButtonProps={{ disabled: !importSelected }}
        confirmLoading={importLoading}
        onCancel={() => setImportFor("")}
        onOk={handleImport}
        width={640}
        destroyOnClose
      >
        <div className="ms-import">
          {importLoading ? (
            <div className="sa-canvas-center">
              <Spin />
            </div>
          ) : importItems.length ? (
            importItems.map((item) => (
              <label key={`${item.template_id}@${item.template_version}`} className="ms-import__item">
                <input
                  type="radio"
                  name="ms-import-template"
                  checked={importSelected === `${item.template_id}@${item.template_version}`}
                  onChange={() => setImportSelected(`${item.template_id}@${item.template_version}`)}
                />
                <span className="ms-import__name">{item.name || item.template_id}</span>
                <span className="ms-import__meta">
                  {item.template_id}@{item.template_version}
                  {item.step_count ? ` · ${item.step_count} 步` : ""}
                </span>
                {item.stale ? <Tag color="orange">待复核</Tag> : null}
              </label>
            ))
          ) : (
            <Empty description="该设备还没有已保存的单设备模板，可以先进入子图直接编排" />
          )}
        </div>
      </Modal>
      <StationGroupPicker
        open={groupPickerOpen}
        groups={stationGroups}
        value={groupPicked}
        onChange={setGroupPicked}
        onCancel={() => {
          setGroupPickerOpen(false);
          setGroupPicked(groupId || undefined);
        }}
        onOk={handleConfirmGroup}
      />
      <SaveTemplateDialog
        open={saveOpen}
        isNew={isCreating}
        template={null}
        saving={saving}
        onCancel={() => setSaveOpen(false)}
        onOk={handleSave}
        idExtra="中文、字母、数字、-、_，2 到 64 个字符"
        versionExtra={isCreating ? "首次保存默认 1.0.0" : "每次保存生成新版本，旧版本不会被覆盖"}
      />
      {inSubgraph ? (
        <AgentComposeDrawer
          open={agentOpen}
          onClose={() => setAgentOpen(false)}
          canvasType="device"
          context={agentContext}
          currentGraph={currentSubgraph?.graph || null}
          sessionKey={`sub:${view.nodeId}:${stationDeviceKey}`}
          scopeLabel={stationNode?.data?.displayName || ""}
          onApply={applyAgentGraph}
        />
      ) : (
        <AgentComposeDrawer
          open={agentOpen}
          onClose={() => setAgentOpen(false)}
          canvasType="multi_station"
          context={agentContext}
          currentGraph={graph}
          sessionKey={`root:${groupId}`}
          scopeLabel={group ? group.name : "演示编排"}
          applyDisabled={running}
          onApply={applyAgentGraph}
        />
      )}
    </CanvasShell>
  );
}

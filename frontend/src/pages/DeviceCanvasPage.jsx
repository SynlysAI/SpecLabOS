import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Alert, Button, Spin, message } from "antd";
import {
  ApartmentOutlined,
  CheckCircleOutlined,
  CompressOutlined,
  RobotOutlined,
  SaveOutlined,
} from "@ant-design/icons";
import CanvasEditor from "../components/canvasKit/CanvasEditor";
import CanvasNode from "../components/canvasKit/CanvasNode";
import CanvasShell from "../components/canvasKit/CanvasShell";
import NodePalette from "../components/canvasKit/NodePalette";
import SaveTemplateDialog from "../components/canvasKit/SaveTemplateDialog";
import AgentComposeDrawer from "../components/canvasAgent/AgentComposeDrawer";
import { DEVICE_NODE_TYPES, buildDeviceNodeMeta } from "../components/deviceCanvas/deviceCanvasRegistry";
import { buildPaletteGroups } from "../components/deviceCanvas/deviceCanvasNodes";
import { createDeviceCanvasModel, localValidate } from "../components/deviceCanvas/deviceCanvasModel";
import {
  fetchDeviceCatalog,
  saveDeviceCanvasTemplate,
  validateDeviceCanvas,
} from "../services/deviceCanvasApi";
import { fetchWorkflowTemplateDetail } from "../services/workflowTemplateApi";
// 内核样式随内核组件引入，先于本页的样式
import "../components/deviceCanvas/device-canvas.css";

const TEMPLATES_ROUTE = "/workflows/templates";
const PALETTE_HINT =
  "点击或拖入画布添加，新节点接到链路末尾；每个节点一进一出。点节点卡片展开参数，再点一次收起。";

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
  if (Array.isArray(detail) && detail.length > 0) {
    return (
      detail.map((item) => item?.message || "").filter(Boolean).join("；") || fallback
    );
  }
  return fallback;
}

/**
 * API 设备画布页：选一台 API 接入设备，把它的能力拖成一条线，保存为工作流模板。
 *
 * Returns:
 *     全屏画板。
 */
export default function DeviceCanvasPage() {
  const params = useParams();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const templateIdParam = params.templateId || "new";
  const versionParam = params.version || "";
  const mode = params.mode || "view";
  const presetDeviceKey = searchParams.get("device_key") || "";
  const isCreating = templateIdParam === "new";

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [detail, setDetail] = useState(null);
  const [title, setTitle] = useState("新建工作流");
  const [deviceKey, setDeviceKey] = useState(presetDeviceKey);
  const [catalog, setCatalog] = useState(null);
  const [initialGraph, setInitialGraph] = useState(null);
  const [graph, setGraph] = useState(null);
  const [serverIssues, setServerIssues] = useState([]);
  const [serverOk, setServerOk] = useState(null);
  const [saveOpen, setSaveOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  // Agent 编排抽屉
  const [agentOpen, setAgentOpen] = useState(false);
  const editorRef = useRef(null);

  const editable = isCreating || mode === "edit";

  // 没带设备直接打开新建地址时，回到模板页去选设备
  useEffect(() => {
    if (isCreating && !presetDeviceKey) {
      navigate(TEMPLATES_ROUTE, { replace: true });
    }
  }, [isCreating, presetDeviceKey, navigate]);

  useEffect(() => {
    if (isCreating) {
      return undefined;
    }
    let cancelled = false;
    setLoading(true);
    (async () => {
      try {
        const data = await fetchWorkflowTemplateDetail(templateIdParam, versionParam);
        if (cancelled) {
          return;
        }
        setDetail(data);
        setTitle(data.name || data.template_id);
        setDeviceKey(data.device_key || "");
        setInitialGraph(
          data.layout && Array.isArray(data.layout.nodes) ? data.layout : null
        );
        setLoadError("");
      } catch (error) {
        if (!cancelled) {
          setLoadError(errorText(error, "模板加载失败"));
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [isCreating, templateIdParam, versionParam]);

  useEffect(() => {
    if (!deviceKey) {
      setCatalog(null);
      return undefined;
    }
    let cancelled = false;
    setLoading(true);
    fetchDeviceCatalog(deviceKey)
      .then((data) => {
        if (!cancelled) {
          setCatalog(data);
          setLoadError("");
        }
      })
      .catch((error) => {
        if (!cancelled) {
          setCatalog(null);
          setLoadError(errorText(error, "设备能力目录加载失败"));
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [deviceKey]);

  const model = useMemo(() => createDeviceCanvasModel(deviceKey), [deviceKey]);
  const nodeTypes = useMemo(
    () => Object.fromEntries(DEVICE_NODE_TYPES.map((type) => [type, CanvasNode])),
    []
  );
  const nodeMeta = useMemo(() => buildDeviceNodeMeta(catalog), [catalog]);
  const paletteGroups = useMemo(() => buildPaletteGroups(catalog), [catalog]);
  const contextValue = useMemo(
    () => ({
      catalog,
      deviceKey,
      getNodeMeta: (type) => nodeMeta[type],
    }),
    [catalog, deviceKey, nodeMeta]
  );

  const handleGraphChange = useCallback((next) => setGraph(next), []);

  // Agent 编排的上下文：设备标识与能力目录，大模型只能从这里面的能力里选
  const agentContext = useMemo(() => ({ device_key: deviceKey, catalog }), [deviceKey, catalog]);

  const localIssues = useMemo(
    () => (graph && catalog ? localValidate(graph.nodes, graph.edges, catalog) : []),
    [graph, catalog]
  );
  const issues = useMemo(() => {
    const seen = new Set(
      localIssues.map((issue) => `${issue.node_id}|${issue.field}`)
    );
    return [
      ...localIssues,
      ...serverIssues.filter(
        (issue) => !seen.has(`${issue.node_id}|${issue.field}`)
      ),
    ];
  }, [localIssues, serverIssues]);
  const structureIssue = issues.find((issue) => !issue.field) || null;

  /**
   * 调服务端校验，返回是否通过。
   *
   * Returns:
   *     校验通过返回 true。
   */
  async function handleValidate() {
    if (!graph || !deviceKey) {
      return false;
    }
    try {
      const result = await validateDeviceCanvas(deviceKey, graph);
      setServerIssues(result.issues || []);
      setServerOk(result.ok);
      if (result.ok) {
        message.success("校验通过");
      } else {
        message.warning(`发现 ${result.issues.length} 个问题`);
      }
      return result.ok;
    } catch (error) {
      message.error(errorText(error, "校验失败"));
      return false;
    }
  }

  /** 点「保存」：先校验，通过后才弹出保存窗口。 */
  async function handleSaveClick() {
    if (localIssues.length > 0) {
      message.warning("请先处理画布上标红的问题");
      return;
    }
    if (await handleValidate()) {
      setSaveOpen(true);
    }
  }

  /**
   * 保存为新模板、新版本，或覆盖当前版本，成功后跳到该版本的编辑地址。
   *
   * Args:
   *     values: 保存窗口的表单值，overwrite 为 True 时覆盖当前版本。
   */
  async function handleSave(values) {
    setSaving(true);
    try {
      const saved = await saveDeviceCanvasTemplate({
        template_id: values.template_id.trim(),
        template_version: values.template_version.trim(),
        device_key: deviceKey,
        name: values.name.trim(),
        remark: values.remark?.trim() || "",
        overwrite: Boolean(values.overwrite),
        graph,
      });
      message.success(
        `${values.overwrite ? "已覆盖" : "已保存"} ${saved.template_id}@${saved.template_version}`
      );
      setSaveOpen(false);
      navigate(
        `/device-canvas/${encodeURIComponent(saved.template_id)}/${encodeURIComponent(saved.template_version)}/edit`,
        { replace: true }
      );
    } catch (error) {
      const detailBody = error?.response?.data?.detail;
      if (error?.response?.status === 409 && detailBody?.next_version) {
        message.warning(`版本已存在，建议改为 ${detailBody.next_version}`);
      } else if (error?.response?.status === 422 && Array.isArray(detailBody)) {
        setServerIssues(detailBody);
        message.warning("校验未通过，请按提示修改");
      } else {
        message.error(errorText(error, "保存失败"));
      }
    } finally {
      setSaving(false);
    }
  }

  const editorKey = `${templateIdParam}:${versionParam}:${deviceKey}`;

  const badge = detail ? (
    <span
      className="sa-canvas-header__badge"
      title={`${detail.template_id}@${detail.template_version}`}
    >
      {detail.template_id}@{detail.template_version}
    </span>
  ) : editable ? (
    <span className="sa-canvas-header__badge is-draft">未保存</span>
  ) : null;

  const validationText = structureIssue
    ? structureIssue.message
    : issues.length
      ? `${issues.length} 个配置问题，点此定位到问题节点`
      : serverOk
        ? "校验通过"
        : serverOk === false
          ? "服务端校验未通过，请重试"
          : "链路完整，点「校验」按设备能力检查";
  const validation =
    editable && catalog && graph
      ? {
          status: issues.length ? "issues" : serverOk ? "ok" : "pending",
          text: validationText,
          onClick: () => {
            const target = issues.find((issue) => issue.node_id);
            if (target) {
              editorRef.current?.focusNode(target.node_id);
            }
          },
        }
      : null;

  return (
    <CanvasShell
      onBack={() => navigate(TEMPLATES_ROUTE)}
      crumb="工作流中心 / 设备工作流画板"
      badge={badge}
      title={title}
      meta={catalog ? `设备：${catalog.name || deviceKey}` : null}
      toolbar={
        <>
          {editable && catalog && (
            <Button icon={<RobotOutlined />} onClick={() => setAgentOpen(true)}>
              Agent 编排
            </Button>
          )}
          {editable && (
            <Button
              icon={<ApartmentOutlined />}
              onClick={() => editorRef.current?.autoLayout()}
            >
              自动布局
            </Button>
          )}
          <Button
            icon={<CompressOutlined />}
            onClick={() => editorRef.current?.fitView({ padding: 0.25, duration: 300 })}
          >
            适配画布
          </Button>
          {editable && (
            <Button icon={<CheckCircleOutlined />} onClick={handleValidate}>
              校验
            </Button>
          )}
          {editable && <Button onClick={() => navigate(TEMPLATES_ROUTE)}>取消</Button>}
          {editable && (
            <Button type="primary" icon={<SaveOutlined />} onClick={handleSaveClick}>
              保存
            </Button>
          )}
        </>
      }
      alert={
        catalog && catalog.info_available === false ? (
          <Alert
            type="warning"
            showIcon
            className="dc-canvas-alert"
            message="设备信息暂不可用，节点库按基本能力显示，任务类型与参数需要手填。"
          />
        ) : null
      }
      palette={
        editable && catalog ? (
          <NodePalette
            groups={paletteGroups}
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
        ) : null
      }
      validation={validation}
    >
      {loading ? (
        <div className="sa-canvas-center">
          <Spin />
        </div>
      ) : loadError ? (
        <Alert type="error" showIcon message={loadError} />
      ) : catalog ? (
        <CanvasEditor
          key={editorKey}
          ref={editorRef}
          nodeTypes={nodeTypes}
          nodeMeta={nodeMeta}
          model={model}
          initialGraph={initialGraph}
          readOnly={!editable}
          contextValue={contextValue}
          issues={issues}
          onChange={handleGraphChange}
        />
      ) : null}
      <SaveTemplateDialog
        open={saveOpen}
        isNew={isCreating}
        template={detail}
        saving={saving}
        allowOverwrite
        onCancel={() => setSaveOpen(false)}
        onOk={handleSave}
      />
      <AgentComposeDrawer
        open={agentOpen}
        onClose={() => setAgentOpen(false)}
        canvasType="device"
        context={agentContext}
        currentGraph={graph}
        sessionKey={`device:${deviceKey}`}
        scopeLabel={catalog ? catalog.name || deviceKey : ""}
        onApply={(next) => editorRef.current?.loadGraph(next)}
      />
    </CanvasShell>
  );
}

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
import AgentComposeDrawer from "../components/canvasAgent/AgentComposeDrawer";
import CanvasEditor from "../components/canvasKit/CanvasEditor";
import CanvasNode from "../components/canvasKit/CanvasNode";
import CanvasShell from "../components/canvasKit/CanvasShell";
import DevicePicker from "../components/canvasKit/DevicePicker";
import NodePalette from "../components/canvasKit/NodePalette";
import SaveTemplateDialog from "../components/canvasKit/SaveTemplateDialog";
import { NODE_MIME, localValidate, workflowToGraph } from "../components/smartaccessCanvas/canvasModel";
import {
  SA_NODE_TYPES,
  SA_PALETTE_HINT,
  buildSaModel,
  buildSaPaletteGroups,
  saNodeMeta,
} from "../components/smartaccessCanvas/saCanvasRegistry";
import { fetchSmartAccessTemplateDetail } from "../services/smartaccessApi";
import {
  fetchSmartAccessDevice,
  saveSmartAccessCanvasTemplate,
  validateSmartAccessCanvas,
} from "../services/smartaccessCanvasApi";

const TEMPLATES_ROUTE = "/workflows/templates";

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
 * SmartAccess 工作流画板页：新建、编辑、只读查看与另存云端模板。
 *
 * Returns:
 *     全屏画板。
 */
export default function SmartAccessCanvasPage() {
  const params = useParams();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const templateIdParam = params.templateId || "new";
  const versionParam = params.version || "";
  const mode = params.mode || "view";
  const sourceDeviceId = searchParams.get("source_device_id") || undefined;
  const presetDeviceId = searchParams.get("device_id") || "";
  const isCopy = searchParams.get("copy") === "1";
  const isCreating = templateIdParam === "new";

  const [loading, setLoading] = useState(!isCreating || Boolean(presetDeviceId));
  const [loadError, setLoadError] = useState("");
  const [detail, setDetail] = useState(null);
  const [title, setTitle] = useState("新建工作流");
  const [device, setDevice] = useState(null);
  const [initialGraph, setInitialGraph] = useState(null);
  const [graph, setGraph] = useState(null);
  const [serverIssues, setServerIssues] = useState([]);
  const [serverOk, setServerOk] = useState(null);
  const [unsupported, setUnsupported] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(isCreating && !presetDeviceId);
  const [saveOpen, setSaveOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  // Agent 编排抽屉
  const [agentOpen, setAgentOpen] = useState(false);
  const editorRef = useRef(null);

  const editable = !unsupported && (isCreating || isCopy || mode === "edit");
  const deviceId = device?.device_id || "";
  const model = useMemo(() => buildSaModel(deviceId), [deviceId]);
  const nodeTypes = useMemo(
    () => Object.fromEntries(SA_NODE_TYPES.map((type) => [type, CanvasNode])),
    []
  );
  const paletteGroups = useMemo(() => buildSaPaletteGroups(), []);
  const contextValue = useMemo(
    () => ({
      anchors: device?.anchors || null,
      viewImages: device?.view_images || {},
      getNodeMeta: (type) => saNodeMeta[type],
    }),
    [device]
  );

  useEffect(() => {
    if (!isCreating) {
      return undefined;
    }
    let cancelled = false;
    if (presetDeviceId) {
      setLoading(true);
      fetchSmartAccessDevice(presetDeviceId)
        .then((deviceData) => {
          if (cancelled) {
            return;
          }
          setDevice(deviceData);
          setInitialGraph(null);
          setLoadError("");
        })
        .catch(() => {
          if (!cancelled) {
            setPickerOpen(true);
          }
        })
        .finally(() => {
          if (!cancelled) {
            setLoading(false);
          }
        });
    }
    return () => {
      cancelled = true;
    };
  }, [isCreating, presetDeviceId]);

  useEffect(() => {
    if (isCreating) {
      return undefined;
    }
    let cancelled = false;
    setLoading(true);
    (async () => {
      try {
        const data = await fetchSmartAccessTemplateDetail(
          templateIdParam,
          versionParam,
          sourceDeviceId
        );
        const deviceData = await fetchSmartAccessDevice(data.anchor_profile);
        if (cancelled) {
          return;
        }
        let flow = null;
        let flagged = false;
        if (data.layout && Array.isArray(data.layout.nodes)) {
          flow = data.layout;
        } else {
          const converted = workflowToGraph(data.workflow);
          flow = {
            format: "sa-canvas/v1",
            device_id: data.anchor_profile,
            nodes: converted.nodes,
            edges: converted.edges,
          };
          flagged = converted.unsupported;
        }
        setDetail(data);
        setTitle(data.name || data.template_id);
        setDevice(deviceData);
        setInitialGraph(flow);
        setUnsupported(flagged);
        setLoadError("");
      } catch (error) {
        if (!cancelled) {
          setLoadError(errorText(error, "模板或设备加载失败"));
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
  }, [isCreating, templateIdParam, versionParam, sourceDeviceId]);

  const handleGraphChange = useCallback((next) => setGraph(next), []);

  // Agent 编排的上下文：设备标识与锚点配置，大模型只能从这些锚点里选
  const agentContext = useMemo(
    () => ({ device_id: deviceId, device_name: device?.name || "", anchors: device?.anchors || null }),
    [deviceId, device]
  );

  const localIssues = useMemo(
    () =>
      graph && device ? localValidate(graph.nodes, graph.edges, device.anchors) : [],
    [graph, device]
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
   * 选定设备后加载其锚点配置。
   *
   * Args:
   *     candidate: 选中的设备，带 device_id。
   */
  function handleDeviceChosen(candidate) {
    setPickerOpen(false);
    setLoading(true);
    fetchSmartAccessDevice(candidate.device_id)
      .then((deviceData) => {
        setDevice(deviceData);
        setInitialGraph(null);
        setLoadError("");
      })
      .catch((error) => {
        message.error(errorText(error, "设备详情加载失败"));
        setPickerOpen(true);
      })
      .finally(() => {
        setLoading(false);
      });
  }

  /**
   * 调服务端按设备锚点校验，返回是否通过。
   *
   * Returns:
   *     校验通过返回 true。
   */
  async function handleValidate() {
    if (!graph || !device) {
      return false;
    }
    try {
      const result = await validateSmartAccessCanvas(device.device_id, graph);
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
      const saved = await saveSmartAccessCanvasTemplate({
        template_id: values.template_id.trim(),
        template_version: values.template_version.trim(),
        device_id: device.device_id,
        name: values.name.trim(),
        remark: values.remark?.trim() || "",
        overwrite: Boolean(values.overwrite),
        graph,
      });
      message.success(
        `${values.overwrite ? "已覆盖" : "已保存"} ${saved.template_id}@${saved.template_version}`
      );
      setSaveOpen(false);
      const base = `/smartaccess-canvas/${encodeURIComponent(saved.template_id)}/${encodeURIComponent(saved.template_version)}`;
      navigate(`${base}/edit?source_device_id=${encodeURIComponent(saved.source_device_id || "")}`, {
        replace: true,
      });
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

  /** 从只读视图进入另存为云端副本。 */
  function startCopy() {
    const base = `/smartaccess-canvas/${encodeURIComponent(detail.template_id)}/${encodeURIComponent(detail.template_version)}`;
    navigate(`${base}/edit?source_device_id=${encodeURIComponent(detail.source_device_id || "")}&copy=1`);
  }

  const editorKey = `${templateIdParam}:${versionParam}:${deviceId}`;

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
          : "链路完整，点「校验」按设备锚点检查";
  const validation =
    editable && device && graph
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
      crumb="工作流中心 / SmartAccess 画板"
      badge={badge}
      title={title}
      meta={device ? `设备：${device.name || device.device_id}` : null}
      toolbar={
        <>
          {editable && device && (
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
          {!editable && (
            <Button
              type="primary"
              disabled={unsupported}
              title={unsupported ? "该模板含画布无法表达的内容" : ""}
              onClick={startCopy}
            >
              另存为云端副本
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
        unsupported ? (
          <Alert
            type="warning"
            showIcon
            style={{ borderRadius: 0 }}
            message="该模板含有画布无法表达的内容，这里只是简化展示，不能另存为云端副本。"
          />
        ) : null
      }
      palette={
        editable && device ? (
          <NodePalette
            groups={paletteGroups}
            hint={SA_PALETTE_HINT}
            onAdd={(item) => editorRef.current?.addNode(item.type)}
            onDragStart={(event, item) => {
              event.dataTransfer.setData(NODE_MIME, item.type);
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
      ) : device ? (
        <CanvasEditor
          key={editorKey}
          ref={editorRef}
          nodeTypes={nodeTypes}
          nodeMeta={saNodeMeta}
          model={model}
          initialGraph={initialGraph}
          readOnly={!editable}
          contextValue={contextValue}
          issues={issues}
          onChange={handleGraphChange}
        />
      ) : null}
      <DevicePicker
        open={pickerOpen}
        kinds={["smartaccess"]}
        description="先选一台设备，画布里的视图与锚点来自它在站端发布的锚点配置。"
        onCancel={() => {
          setPickerOpen(false);
          if (!device) {
            navigate(TEMPLATES_ROUTE);
          }
        }}
        onConfirm={handleDeviceChosen}
      />
      <SaveTemplateDialog
        open={saveOpen}
        isNew={isCreating || isCopy}
        template={detail}
        saving={saving}
        idExtra="中文、字母、数字、-、_，2 到 64 个字符；站端会把它当作目录名"
        versionExtra={
          isCreating || isCopy ? "" : "每次保存生成新版本，旧版本不会被覆盖"
        }
        allowOverwrite
        onCancel={() => setSaveOpen(false)}
        onOk={handleSave}
      />
      <AgentComposeDrawer
        open={agentOpen}
        onClose={() => setAgentOpen(false)}
        canvasType="smartaccess"
        context={agentContext}
        currentGraph={graph}
        sessionKey={`smartaccess:${deviceId}`}
        scopeLabel={device ? device.name || deviceId : ""}
        onApply={(next) => editorRef.current?.loadGraph(next)}
      />
    </CanvasShell>
  );
}

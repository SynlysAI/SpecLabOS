import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Alert, Button, Space, Spin, message } from "antd";
import {
  ApartmentOutlined,
  ArrowLeftOutlined,
  CheckCircleFilled,
  CheckCircleOutlined,
  CompressOutlined,
  ExclamationCircleOutlined,
  SaveOutlined,
} from "@ant-design/icons";
import CanvasEditor from "../components/smartaccessCanvas/CanvasEditor";
import DevicePicker from "../components/smartaccessCanvas/DevicePicker";
import NodePalette from "../components/smartaccessCanvas/NodePalette";
import SaveTemplateDialog from "../components/smartaccessCanvas/SaveTemplateDialog";
import {
  NODE_MIME,
  localValidate,
  workflowToGraph,
} from "../components/smartaccessCanvas/canvasModel";
import { fetchSmartAccessTemplateDetail } from "../services/smartaccessApi";
import {
  fetchSmartAccessDevice,
  saveSmartAccessCanvasTemplate,
  validateSmartAccessCanvas,
} from "../services/smartaccessCanvasApi";
import "../styles/smartaccess-canvas.css";

const TEMPLATES_ROUTE = "/workflows/smartaccess-templates";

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
 * 拼出画板路由。
 *
 * Args:
 *     templateId: 模板 ID。
 *     version: 模板版本。
 *     mode: edit 或 view。
 *     sourceDeviceId: 模板所在执行端 ID。
 *
 * Returns:
 *     画板路由地址。
 */
function canvasRoute(templateId, version, mode, sourceDeviceId) {
  const base = `/smartaccess-canvas/${encodeURIComponent(
    templateId
  )}/${encodeURIComponent(version)}/${mode}`;
  return `${base}?source_device_id=${encodeURIComponent(sourceDeviceId || "")}`;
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
  const isCopy = searchParams.get("copy") === "1";
  const isCreating = templateIdParam === "new";

  const [loading, setLoading] = useState(!isCreating);
  const [loadError, setLoadError] = useState("");
  const [detail, setDetail] = useState(null);
  const [title, setTitle] = useState("新建工作流");
  const [device, setDevice] = useState(null);
  const [initialGraph, setInitialGraph] = useState(null);
  const [graph, setGraph] = useState(null);
  const [serverIssues, setServerIssues] = useState([]);
  const [serverOk, setServerOk] = useState(null);
  const [unsupported, setUnsupported] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(isCreating);
  const [saveOpen, setSaveOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const editorRef = useRef(null);

  const editable = !unsupported && (isCreating || isCopy || mode === "edit");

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
   *     candidate: 选中的设备。
   */
  async function handleDeviceChosen(candidate) {
    setPickerOpen(false);
    setLoading(true);
    try {
      const deviceData = await fetchSmartAccessDevice(candidate.device_id);
      setDevice(deviceData);
      setInitialGraph(null);
      setLoadError("");
    } catch (error) {
      message.error(errorText(error, "设备详情加载失败"));
      setPickerOpen(true);
    } finally {
      setLoading(false);
    }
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

  /**
   * 点「保存」：先校验，通过后才弹出保存窗口。
   */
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
   * 保存为新模板或新版本，成功后跳到该版本的编辑地址。
   *
   * Args:
   *     values: 保存窗口的表单值。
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
        graph,
      });
      message.success(`已保存 ${saved.template_id}@${saved.template_version}`);
      setSaveOpen(false);
      navigate(
        canvasRoute(
          saved.template_id,
          saved.template_version,
          "edit",
          saved.source_device_id
        ),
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

  /**
   * 从只读视图进入另存为云端副本。
   */
  function startCopy() {
    navigate(
      `${canvasRoute(
        detail.template_id,
        detail.template_version,
        "edit",
        detail.source_device_id
      )}&copy=1`
    );
  }

  /**
   * 节点库开始拖拽时登记动作类型。
   *
   * Args:
   *     event: 拖拽事件。
   *     type: 动作类型。
   */
  function handlePaletteDragStart(event, type) {
    event.dataTransfer.setData(NODE_MIME, type);
    event.dataTransfer.effectAllowed = "move";
  }

  const editorKey = `${templateIdParam}:${versionParam}:${device?.device_id || ""}`;

  return (
    <div className="sa-canvas-page">
      <header className="sa-canvas-header">
        <div className="sa-canvas-header__strip">
          <Button
            className="sa-canvas-header__back"
            type="text"
            size="small"
            icon={<ArrowLeftOutlined />}
            onClick={() => navigate(TEMPLATES_ROUTE)}
          >
            返回
          </Button>
          <span className="sa-canvas-header__crumb">工作流中心 / SmartAccess 画板</span>
          <div className="sa-canvas-header__spacer" />
          {detail ? (
            <span className="sa-canvas-header__badge" title={`${detail.template_id}@${detail.template_version}`}>
              {detail.template_id}@{detail.template_version}
            </span>
          ) : editable ? (
            <span className="sa-canvas-header__badge is-draft">未保存</span>
          ) : null}
        </div>
        <div className="sa-canvas-toolbar">
          <div className="sa-canvas-toolbar__heading">
            <span className="sa-canvas-toolbar__title" title={title}>
              {title}
            </span>
            {device ? (
              <span className="sa-canvas-toolbar__meta">
                设备：{device.name || device.device_id}
              </span>
            ) : null}
          </div>
          <div className="sa-canvas-header__spacer" />
          <Space size={8}>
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
            {editable && (
              <Button onClick={() => navigate(TEMPLATES_ROUTE)}>取消</Button>
            )}
            {editable && (
              <Button type="primary" icon={<SaveOutlined />} onClick={handleSaveClick}>
                保存
              </Button>
            )}
          </Space>
        </div>
      </header>
      {unsupported && (
        <Alert
          type="warning"
          showIcon
          style={{ borderRadius: 0 }}
          message="该模板含有画布无法表达的内容，这里只是简化展示，不能另存为云端副本。"
        />
      )}
      <div className="sa-canvas-body">
        {editable && device ? (
          <NodePalette
            onAdd={(type) => editorRef.current?.addNode(type)}
            onDragStart={handlePaletteDragStart}
          />
        ) : null}
        <main className="sa-canvas-canvas">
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
              deviceId={device.device_id}
              initialGraph={initialGraph}
              readOnly={!editable}
              anchors={device.anchors}
              viewImages={device.view_images}
              issues={issues}
              onChange={handleGraphChange}
            />
          ) : null}
        </main>
      </div>
      {editable && device && graph ? (
        <div
          className={`sa-canvas-validation${issues.length ? " has-issues" : ""}`}
          role="status"
          style={{ cursor: issues.length ? "pointer" : "default" }}
          onClick={() => {
            const target = issues.find((issue) => issue.node_id);
            if (target) {
              editorRef.current?.focusNode(target.node_id);
            }
          }}
        >
          {issues.length ? (
            <ExclamationCircleOutlined />
          ) : serverOk ? (
            <CheckCircleFilled />
          ) : null}
          {structureIssue
            ? structureIssue.message
            : issues.length
              ? `${issues.length} 个配置问题，点此定位到问题节点`
              : serverOk
                ? "校验通过"
                : serverOk === false
                  ? "服务端校验未通过，请重试"
                  : "链路完整，点「校验」按设备锚点检查"}
        </div>
      ) : null}
      <DevicePicker
        open={pickerOpen}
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
        onCancel={() => setSaveOpen(false)}
        onOk={handleSave}
      />
    </div>
  );
}

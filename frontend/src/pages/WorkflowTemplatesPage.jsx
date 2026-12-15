import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Button,
  Card,
  Descriptions,
  Drawer,
  Empty,
  Form,
  Input,
  Modal,
  Select,
  Space,
  Table,
  Tag,
  Typography,
  message,
} from "antd";
import {
  CopyOutlined,
  DeleteOutlined,
  EditOutlined,
  EyeOutlined,
  PlayCircleOutlined,
  PlusOutlined,
  ReloadOutlined,
  ThunderboltOutlined,
} from "@ant-design/icons";

import DevicePicker from "../components/canvasKit/DevicePicker";
import {
  DEMO_DEVICE_TYPE,
  DEMO_TEMPLATE_ID,
  DEMO_TEMPLATE_NAME,
  DEMO_TEMPLATE_REMARK,
  DEMO_TEMPLATE_VERSION,
  buildDemoWorkflow,
} from "../components/deviceCanvas/demoWorkflow";
import PageToolbar from "../components/PageToolbar";
import StatusTag from "../components/StatusTag";
import { fetchDeviceCatalog, saveDeviceCanvasTemplate } from "../services/deviceCanvasApi";
import { fetchDevices } from "../services/deviceApi";
import {
  createSmartAccessRun,
  deleteSmartAccessTemplate,
  fetchSmartAccessTemplateDetail,
} from "../services/smartaccessApi";
import { createWorkflowRun } from "../services/workflowApi";
import {
  deleteWorkflowTemplate,
  fetchWorkflowTemplateDetail,
  fetchWorkflowTemplates,
} from "../services/workflowTemplateApi";

const { Text } = Typography;

const EMPTY_FILTERS = { keyword: "", access_type: "all", source: "all" };

const ACCESS_TYPE_OPTIONS = [
  { label: "全部接入方式", value: "all" },
  { label: "API 接入", value: "api" },
  { label: "SmartAccess 接入", value: "smartaccess" },
];

const SOURCE_OPTIONS = [
  { label: "全部来源", value: "all" },
  { label: "云端创建", value: "web" },
  { label: "站端发布", value: "smartaccess" },
];

const SOURCE_LABELS = { web: "云端创建", smartaccess: "站端发布" };
const ACCESS_LABELS = { api: "API 接入", smartaccess: "SmartAccess 接入" };
const INPUT_PLACEHOLDER = "{input}";

/**
 * 判断文本或列表中是否包含运行时输入占位符。
 *
 * Args:
 *     value: 待检查的文本或文本列表。
 *
 * Returns:
 *     包含 {input} 占位符时返回 true。
 */
function containsInputPlaceholder(value) {
  if (typeof value === "string") {
    return value.includes(INPUT_PLACEHOLDER);
  }
  if (Array.isArray(value)) {
    return value.some((item) => containsInputPlaceholder(item));
  }
  return false;
}

/**
 * 提取 SmartAccess 工作流里需要用户填写的运行时输入。
 *
 * Args:
 *     workflow: SmartAccess 工作流定义。
 *
 * Returns:
 *     运行时输入字段列表，每项含 key 与 label。
 */
function getSmartAccessRuntimeFields(workflow) {
  const steps = Array.isArray(workflow?.steps) ? workflow.steps : [];
  return steps.flatMap((step) => {
    const isTypeInput =
      step?.action === "type" &&
      step?.input_mode === "free" &&
      containsInputPlaceholder(step?.value);
    const isOcrInput =
      step?.action === "ocr" &&
      containsInputPlaceholder([step?.expected_text, step?.expected_candidates || []]);
    if (!isTypeInput && !isOcrInput) {
      return [];
    }
    return [
      {
        key: String(step?.id || ""),
        label: [
          step?.id || "未命名步骤",
          step?.action === "type" ? "输入" : "OCR识别",
          step?.anchor_id,
        ]
          .filter(Boolean)
          .join(" / "),
      },
    ];
  });
}

/**
 * 把 API 模板的运行时输入键拆成给人看的标签。
 *
 * Args:
 *     key: 形如 step-1.params.params.sample_name 的键。
 *
 * Returns:
 *     形如「step-1 · params.sample_name」的标签。
 */
function describeRuntimeKey(key) {
  const [stepId, ...rest] = String(key).split(".");
  const path = rest.join(".").replace(/^params\./, "");
  return path ? `${stepId} · ${path}` : stepId;
}

/**
 * 把对象格式化为可读 JSON 文本。
 *
 * Args:
 *     value: 需要展示的数据。
 *
 * Returns:
 *     格式化后的文本。
 */
function formatJson(value) {
  try {
    return JSON.stringify(value || {}, null, 2);
  } catch (error) {
    return "{}";
  }
}

/**
 * 提取接口错误中的可读提示。
 *
 * Args:
 *     error: axios 请求异常对象。
 *     fallback: 后端未返回可读信息时的兜底提示。
 *
 * Returns:
 *     可读的错误文本。
 */
function getRequestErrorMessage(error, fallback) {
  const detail = error?.response?.data?.detail;
  if (typeof detail === "string" && detail.trim()) {
    if (detail.startsWith("无设备控制权限")) {
      return "无设备控制权限，请联系管理员申请";
    }
    return detail;
  }
  if (Array.isArray(detail) && detail.length > 0) {
    return (
      detail.map((item) => item?.msg || item?.message || "").filter(Boolean).join("；") ||
      fallback
    );
  }
  const messageText = error?.response?.data?.message;
  if (typeof messageText === "string" && messageText.trim()) {
    return messageText;
  }
  if (detail && typeof detail.message === "string" && detail.message.trim()) {
    return detail.message;
  }
  return fallback;
}

/**
 * 工作流模板页：API 接入与 SmartAccess 接入的模板放在同一个列表里。
 *
 * Returns:
 *     模板列表、下发抽屉与新建入口。
 */
export default function WorkflowTemplatesPage() {
  const navigate = useNavigate();
  const [filterForm] = Form.useForm();
  const [runForm] = Form.useForm();
  const [runtimeInputForm] = Form.useForm();
  const [templates, setTemplates] = useState([]);
  const [deviceNames, setDeviceNames] = useState({});
  const [detail, setDetail] = useState(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [runtimeInputModalOpen, setRuntimeInputModalOpen] = useState(false);
  const [runtimeFields, setRuntimeFields] = useState([]);
  const [pendingRunValues, setPendingRunValues] = useState(null);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [loading, setLoading] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);
  const [demoLoading, setDemoLoading] = useState(false);

  /**
   * 加载模板列表。
   *
   * Args:
   *     filters: 当前筛选条件。
   */
  async function loadTemplates(filters = filterForm.getFieldsValue()) {
    setLoading(true);
    try {
      const items = await fetchWorkflowTemplates(filters);
      setTemplates(items);
      setLoadFailed(false);
    } catch (error) {
      setTemplates([]);
      setLoadFailed(true);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    filterForm.setFieldsValue(EMPTY_FILTERS);
    loadTemplates(EMPTY_FILTERS);
  }, []);

  useEffect(() => {
    let cancelled = false;
    fetchDevices()
      .then((items) => {
        if (cancelled) {
          return;
        }
        setDeviceNames(Object.fromEntries(items.map((item) => [item.key, item.name])));
      })
      .catch(() => {
        if (!cancelled) {
          setDeviceNames({});
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  /**
   * 模板目标设备的显示名，查不到名称时显示设备标识。
   *
   * Args:
   *     record: 模板列表项。
   *
   * Returns:
   *     设备名称。
   */
  function deviceName(record) {
    const key = record.device_key || record.anchor_profile || "";
    if (!key) {
      return "--";
    }
    const lookupKey =
      record.access_type === "api" ? key : `smartaccess:${key}`;
    return deviceNames[lookupKey] || key;
  }

  const columns = [
    { title: "模板 ID", dataIndex: "template_id", key: "template_id" },
    { title: "版本", dataIndex: "template_version", key: "template_version" },
    { title: "名称", dataIndex: "name", key: "name" },
    {
      title: "接入方式",
      dataIndex: "access_type",
      key: "access_type",
      render: (value) => (
        <Tag color={value === "api" ? "geekblue" : "blue"}>{ACCESS_LABELS[value] || value}</Tag>
      ),
    },
    {
      title: "来源",
      dataIndex: "source",
      key: "source",
      render: (value, record) => (
        <Space size={4}>
          <Tag color={value === "web" ? "blue" : "default"}>
            {SOURCE_LABELS[value] || "站端发布"}
          </Tag>
          {record.stale ? <Tag color="orange">待复核</Tag> : null}
        </Space>
      ),
    },
    {
      title: "目标设备",
      dataIndex: "device_key",
      key: "device_key",
      render: (value, record) => (
        <span title={value || ""}>{deviceName(record)}</span>
      ),
    },
    { title: "步骤数", dataIndex: "step_count", key: "step_count" },
    { title: "发布人", dataIndex: "published_by", key: "published_by" },
    { title: "发布时间", dataIndex: "published_at", key: "published_at" },
    {
      title: "操作",
      key: "actions",
      render: (_, record) => {
        const isApi = record.access_type === "api";
        const base = isApi
          ? `/device-canvas/${encodeURIComponent(record.template_id)}/${encodeURIComponent(record.template_version)}`
          : `/smartaccess-canvas/${encodeURIComponent(record.template_id)}/${encodeURIComponent(record.template_version)}`;
        const query = `?source_device_id=${encodeURIComponent(record.source_device_id || "")}`;
        return (
          <Space size={0}>
            {isApi || record.source === "web" ? (
              <Button
                type="link"
                size="small"
                icon={<EditOutlined />}
                onClick={(e) => {
                  e.stopPropagation();
                  navigate(isApi ? `${base}/edit` : `${base}/edit${query}`);
                }}
              >
                编辑
              </Button>
            ) : (
              <>
                <Button
                  type="link"
                  size="small"
                  icon={<EyeOutlined />}
                  onClick={(e) => {
                    e.stopPropagation();
                    navigate(`${base}/view${query}`);
                  }}
                >
                  查看
                </Button>
                <Button
                  type="link"
                  size="small"
                  icon={<CopyOutlined />}
                  onClick={(e) => {
                    e.stopPropagation();
                    navigate(`${base}/edit${query}&copy=1`);
                  }}
                >
                  另存
                </Button>
              </>
            )}
            <Button
              type="link"
              size="small"
              icon={<PlayCircleOutlined />}
              onClick={(e) => {
                e.stopPropagation();
                openDispatch(record);
              }}
            >
              下发
            </Button>
            <Button
              type="link"
              danger
              size="small"
              icon={<DeleteOutlined />}
              onClick={(e) => {
                e.stopPropagation();
                handleDelete(record);
              }}
            >
              删除
            </Button>
          </Space>
        );
      },
    },
  ];

  /**
   * 打开发下发抽屉并加载模板详情。
   *
   * Args:
   *     record: 模板列表项。
   */
  async function openDispatch(record) {
    setDrawerOpen(true);
    setDetailLoading(true);
    setDetail(record);
    try {
      const data =
        record.access_type === "api"
          ? await fetchWorkflowTemplateDetail(record.template_id, record.template_version)
          : await fetchSmartAccessTemplateDetail(
              record.template_id,
              record.template_version,
              record.source_device_id
            );
      setDetail(data);
      if (record.access_type === "api") {
        setRuntimeFields(
          (data.runtime_input_keys || []).map((key) => ({ key, label: describeRuntimeKey(key) }))
        );
      } else {
        setRuntimeFields([]);
        runForm.setFieldsValue({
          smartaccess_node_id: data.source_device_id || "",
          target_device_id: data.anchor_profile || "",
        });
      }
    } catch (error) {
      // 详情加载失败时清掉上一个模板残留的输入与表单值，并发起按钮因缺少模板信息而不会提交。
      setDetail(null);
      setRuntimeFields([]);
      runForm.resetFields();
      message.error("模板详情加载失败，请关闭后重试");
    } finally {
      setDetailLoading(false);
    }
  }

  /**
   * 发起运行。
   *
   * Args:
   *     values: SmartAccess 的运行表单值，API 模板不用。
   *     runtimeInputs: 运行时输入，键是运行时输入的键或 SmartAccess 的步骤 ID。
   *
   * Returns:
   *     发起成功返回 true。
   */
  async function submitRun(values, runtimeInputs = {}) {
    if (!detail?.template_id || !detail?.template_version) {
      return false;
    }
    setSubmitting(true);
    try {
      if (detail.access_type === "api") {
        await createWorkflowRun({
          template_id: detail.template_id,
          template_version: detail.template_version,
          runtime_inputs: runtimeInputs,
        });
        message.success("任务已发起");
      } else {
        await createSmartAccessRun({
          template_id: detail.template_id,
          template_version: detail.template_version,
          smartaccess_node_id:
            values?.smartaccess_node_id || detail.source_device_id || "",
          target_device_id: values?.target_device_id || detail.anchor_profile || "",
          runtime_inputs: runtimeInputs,
          requested_by: "web",
        });
        message.success("SmartAccess 任务已发起");
      }
      setDrawerOpen(false);
      return true;
    } catch (error) {
      message.error(`任务发起失败：${getRequestErrorMessage(error, "请稍后重试")}`);
      return false;
    } finally {
      setSubmitting(false);
    }
  }

  /**
   * 点「发起运行」：有运行时输入先弹窗填写，没有就直接发起。
   *
   * Args:
   *     values: SmartAccess 的运行表单值；API 模板没有表单，不传。
   */
  async function handleRunSubmit(values) {
    const fields =
      detail?.access_type === "api"
        ? runtimeFields
        : getSmartAccessRuntimeFields(detail?.workflow);
    if (fields.length === 0) {
      await submitRun(values);
      return;
    }
    runtimeInputForm.resetFields();
    setRuntimeFields(fields);
    setPendingRunValues(values || null);
    setRuntimeInputModalOpen(true);
  }

  /** 填完运行时输入后发起运行。 */
  async function submitRuntimeInputs() {
    const values = await runtimeInputForm.validateFields();
    const started = await submitRun(
      pendingRunValues || runForm.getFieldsValue(),
      values.runtime_inputs || {}
    );
    if (started) {
      setRuntimeInputModalOpen(false);
      setPendingRunValues(null);
    }
  }

  /**
   * 删除模板。
   *
   * Args:
   *     record: 模板记录。
   */
  function handleDelete(record) {
    Modal.confirm({
      title: "确认删除",
      content: `确定要删除模板 ${record.template_id}@${record.template_version} 吗？`,
      okText: "确认删除",
      okType: "danger",
      cancelText: "取消",
      onOk: async () => {
        try {
          if (record.access_type === "api") {
            await deleteWorkflowTemplate(record.template_id, record.template_version);
          } else {
            await deleteSmartAccessTemplate(
              record.template_id,
              record.template_version,
              record.source_device_id
            );
          }
          message.success("模板已删除");
          loadTemplates();
        } catch {
          message.error("模板删除失败");
        }
      },
    });
  }

  /**
   * 选定设备后进入对应的画布。
   *
   * Args:
   *     candidate: 选中的设备。
   */
  function handleDeviceChosen(candidate) {
    setPickerOpen(false);
    if (candidate.kind === "api") {
      navigate(`/device-canvas/new?device_key=${encodeURIComponent(candidate.key)}`);
      return;
    }
    navigate(`/smartaccess-canvas/new?device_id=${encodeURIComponent(candidate.device_id)}`);
  }

  /**
   * 载入演示模板：找到演示设备，按它的能力目录生成一条走完标准任务生命周期的模板并保存。
   *
   * 模板标识与版本固定，重复载入时同版本覆盖。
   */
  async function handleLoadDemo() {
    setDemoLoading(true);
    try {
      const items = await fetchDevices({ includeSmartAccess: false });
      const demo = items.find((item) => item.device_type === DEMO_DEVICE_TYPE);
      if (!demo) {
        message.warning("未找到演示设备：请在 config/gateway.yaml 里添加 demo 包的实例后重启后端");
        return;
      }
      const catalog = await fetchDeviceCatalog(demo.key);
      const graph = buildDemoWorkflow(demo.key, catalog);
      if (!graph) {
        message.error("演示设备的能力目录不完整，无法生成演示模板");
        return;
      }
      await saveDeviceCanvasTemplate({
        template_id: DEMO_TEMPLATE_ID,
        template_version: DEMO_TEMPLATE_VERSION,
        device_key: demo.key,
        name: DEMO_TEMPLATE_NAME,
        remark: DEMO_TEMPLATE_REMARK,
        overwrite: true,
        graph,
      });
      message.success(`已载入演示模板：${DEMO_TEMPLATE_NAME}@${DEMO_TEMPLATE_VERSION}`);
      loadTemplates();
    } catch (error) {
      message.error(getRequestErrorMessage(error, "载入演示模板失败"));
    } finally {
      setDemoLoading(false);
    }
  }

  const isApiDetail = detail?.access_type === "api";

  return (
    <section className="page-section">
      <PageToolbar />
      <div style={{ marginBottom: 16 }}>
        <Text type="secondary">
          工作流模板：API 接入与 SmartAccess 接入的模板都在这里，云端创建的可进画布编辑。
        </Text>
      </div>
      <Card
        title="工作流模板"
        extra={
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <Button type="primary" icon={<PlusOutlined />} onClick={() => setPickerOpen(true)}>
              新建工作流
            </Button>
            <Button
              icon={<ThunderboltOutlined />}
              loading={demoLoading}
              onClick={handleLoadDemo}
              title="基于演示设备生成一条走完标准任务生命周期的模板"
            >
              载入演示模板
            </Button>
            <Form form={filterForm} layout="inline" onFinish={loadTemplates}>
              <Form.Item name="keyword" style={{ marginBottom: 0 }}>
                <Input allowClear placeholder="搜索模板 ID 或名称" style={{ width: 200 }} />
              </Form.Item>
              <Form.Item name="access_type" style={{ marginBottom: 0 }}>
                <Select options={ACCESS_TYPE_OPTIONS} style={{ width: 150 }} />
              </Form.Item>
              <Form.Item name="source" style={{ marginBottom: 0 }}>
                <Select options={SOURCE_OPTIONS} style={{ width: 130 }} />
              </Form.Item>
              <Form.Item style={{ marginBottom: 0 }}>
                <Space>
                  <Button htmlType="submit" type="primary">
                    查询
                  </Button>
                  <Button
                    icon={<ReloadOutlined />}
                    onClick={() => {
                      filterForm.resetFields();
                      filterForm.setFieldsValue(EMPTY_FILTERS);
                      loadTemplates(EMPTY_FILTERS);
                    }}
                  >
                    重置
                  </Button>
                </Space>
              </Form.Item>
            </Form>
          </div>
        }
      >
        <Table
          rowKey={(record) =>
            `${record.access_type}:${record.template_id}:${record.template_version}:${record.source_device_id || ""}`
          }
          columns={columns}
          dataSource={templates}
          loading={loading}
          pagination={{ pageSize: 8, showSizeChanger: false }}
          locale={{
            emptyText: loadFailed ? (
              <Empty description="模板接口暂不可用" />
            ) : (
              <Empty description="暂无工作流模板" />
            ),
          }}
          onRow={(record) => ({
            onClick: () => openDispatch(record),
            style: { cursor: "pointer" },
          })}
        />
      </Card>
      <Drawer
        title={detail ? `${detail.template_id}@${detail.template_version}` : "模板详情"}
        width={720}
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        destroyOnClose
      >
        <Space direction="vertical" size={16} style={{ width: "100%" }}>
          <Descriptions column={1} size="small" bordered>
            <Descriptions.Item label="名称">{detail?.name || "--"}</Descriptions.Item>
            <Descriptions.Item label="模板状态">
              <StatusTag status={detail?.status} />
            </Descriptions.Item>
            <Descriptions.Item label="接入方式">
              {ACCESS_LABELS[detail?.access_type] || "--"}
            </Descriptions.Item>
            <Descriptions.Item label="目标设备">
              {detail ? deviceName(detail) : "--"}
            </Descriptions.Item>
            {isApiDetail ? null : (
              <Descriptions.Item label="发布执行端">
                {detail?.source_device_id || "--"}
              </Descriptions.Item>
            )}
            <Descriptions.Item label="来源">
              {SOURCE_LABELS[detail?.source] || "站端发布"}
              {detail?.stale ? (
                <Tag color="orange" style={{ marginLeft: 8 }}>
                  设备能力或锚点已更新，请复核
                </Tag>
              ) : null}
            </Descriptions.Item>
            <Descriptions.Item label="备注">{detail?.remark || "--"}</Descriptions.Item>
            <Descriptions.Item label="发布人">{detail?.published_by || "--"}</Descriptions.Item>
            <Descriptions.Item label="步骤数">
              {detail?.step_count ?? detail?.workflow?.steps?.length ?? "--"}
            </Descriptions.Item>
            <Descriptions.Item label="发布时间">{detail?.published_at || "--"}</Descriptions.Item>
          </Descriptions>
          {isApiDetail ? (
            <>
              <Button
                type="primary"
                icon={<PlayCircleOutlined />}
                loading={submitting}
                disabled={detailLoading}
                onClick={() => handleRunSubmit()}
              >
                发起运行
              </Button>
              <Card size="small" title="工作流步骤">
                <ol style={{ margin: 0, paddingLeft: 20 }}>
                  {(detail?.workflow?.steps || []).map((step) => (
                    <li key={step.step_id}>
                      {step.display_name || step.step_id}
                      <Text type="secondary" style={{ marginLeft: 8 }}>
                        {step.action_key}
                      </Text>
                    </li>
                  ))}
                </ol>
              </Card>
            </>
          ) : (
            <>
              <Form form={runForm} layout="vertical" onFinish={handleRunSubmit}>
                <Form.Item
                  label="SmartAccess 执行端电脑"
                  name="smartaccess_node_id"
                  rules={[{ required: true, message: "请输入 SmartAccess 执行端电脑 ID" }]}
                >
                  <Input placeholder="例如 lab-pc-01" />
                </Form.Item>
                <Form.Item
                  label="目标设备/软件"
                  name="target_device_id"
                  rules={[{ required: true, message: "请输入目标设备或软件标识" }]}
                >
                  <Input placeholder="例如 vpn软件、weixin" />
                </Form.Item>
                <Button
                  type="primary"
                  htmlType="submit"
                  icon={<PlayCircleOutlined />}
                  loading={submitting}
                  disabled={detailLoading}
                >
                  发起运行
                </Button>
              </Form>
              <Card size="small" title="模板工作流">
                <pre
                  style={{
                    margin: 0,
                    padding: 16,
                    borderRadius: 8,
                    background: "#f7f8fc",
                    overflowX: "auto",
                    whiteSpace: "pre-wrap",
                    wordBreak: "break-word",
                    fontSize: 13,
                    lineHeight: 1.6,
                  }}
                >
                  {formatJson(detail?.workflow)}
                </pre>
              </Card>
            </>
          )}
        </Space>
      </Drawer>
      <Modal
        title="填写运行时输入"
        open={runtimeInputModalOpen}
        okText="确认发起"
        cancelText="取消"
        confirmLoading={submitting}
        onOk={submitRuntimeInputs}
        onCancel={() => setRuntimeInputModalOpen(false)}
        destroyOnClose
      >
        <Text type="secondary">请填写工作流本次运行所需的输入内容。</Text>
        <Form form={runtimeInputForm} layout="vertical" style={{ marginTop: 16 }}>
          {runtimeFields.map((field) => (
            <Form.Item
              key={field.key}
              label={field.label}
              name={["runtime_inputs", field.key]}
              rules={[{ required: true, message: "请输入内容" }]}
            >
              <Input placeholder="请输入内容" allowClear />
            </Form.Item>
          ))}
        </Form>
      </Modal>
      <DevicePicker
        open={pickerOpen}
        onCancel={() => setPickerOpen(false)}
        onConfirm={handleDeviceChosen}
      />
    </section>
  );
}

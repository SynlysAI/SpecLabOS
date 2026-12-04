import React, { useEffect, useMemo, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Col,
  DatePicker,
  Descriptions,
  Drawer,
  Empty,
  Form,
  Input,
  Modal,
  Row,
  Select,
  Space,
  Statistic,
  Table,
  Tag,
  Tooltip,
  Typography,
  message
} from "antd";
import {
  DatabaseOutlined,
  DeleteOutlined,
  DownloadOutlined,
  FileSearchOutlined,
  HddOutlined,
  ReloadOutlined,
  SearchOutlined
} from "@ant-design/icons";
import zhCN from "antd/locale/zh_CN";
import dayjs from "dayjs";
import "dayjs/locale/zh-cn";

import PageToolbar from "../components/PageToolbar";
import StatusTag from "../components/StatusTag";
import { formatDateTime } from "../utils/datetime";
import {
  deleteDataAsset,
  deleteDataAssetFile,
  downloadDataAssetFile,
  downloadDataAssetZip,
  downloadDataAssetsZip,
  fetchDataAssetFiles,
  fetchDataAssetOverview,
  fetchDataAssets
} from "../services/dataAssetApi";

const { Paragraph, Text } = Typography;

const DEFAULT_OVERVIEW = {
  asset_count: 0,
  file_count: 0,
  total_size: 0,
  device_count: 0,
  collector_count: 0,
  latest_ingested_at: "",
  data_type_distribution: [],
  device_distribution: [],
  collector_distribution: []
};

const DEFAULT_FILTERS = {
  keyword: "",
  // 下拉类筛选项未选择时必须是 undefined：空字符串会被 Select 当成一项空值，占位文字就不显示了。
  device_id: undefined,
  collector_id: "",
  data_type: undefined,
  asset_kind: undefined,
  ingested_range: null,
  limit: 100
};

/**
 * 筛选栏表单的类名，全局样式中用它把字段名排成控件上方的小号浅色文字。
 */
const FILTER_FORM_CLASS = "asset-filter-form";

/**
 * 筛选栏各表单项的通用样式：去掉表单项自带的底部外边距，统一由表单的 gap 控制间距。
 */
const FILTER_ITEM_STYLE = { marginBottom: 0 };

/**
 * 入库时间范围选择器弹层的类名，全局样式中用它把范围选择改成只显示一个日历。
 */
const INGESTED_RANGE_POPUP_CLASS = "ingested-range-picker-dropdown";

/**
 * 筛选栏控件宽度（像素）。字段名已显示在控件上方，占位文字只需表达“全部”或取值范围。
 */
const FILTER_WIDTHS = {
  device: 230,
  ingestedRange: 230,
  keyword: 210,
  collector: 138,
  select: 124
};

/**
 * 资产类型中文标签，与 SmartAccess 采集器监听类型保持一致。
 */
const ASSET_KIND_LABELS = {
  file: "文件",
  directory: "目录资产"
};

const ASSET_KIND_OPTIONS = [
  { label: "文件", value: "file" },
  { label: "目录资产", value: "directory" }
];

/**
 * 入库时间快捷区间（按天），点击时才按当前时间计算，避免页面长时间打开后区间过期。
 */
const INGESTED_TIME_PRESETS = [
  { label: "今天", value: () => [dayjs().startOf("day"), dayjs().endOf("day")] },
  {
    label: "近 7 天",
    value: () => [dayjs().subtract(6, "day").startOf("day"), dayjs().endOf("day")]
  },
  {
    label: "近 30 天",
    value: () => [dayjs().subtract(29, "day").startOf("day"), dayjs().endOf("day")]
  }
];

const CHART_COLORS = ["#1677ff", "#52c41a", "#faad14", "#722ed1", "#13c2c2", "#f5222d"];

/**
 * 数据类型中文标签，与 SmartAccess 采集器 DATA_TYPE_OPTIONS 保持一致。
 */
const DATA_TYPE_LABELS = {
  device_log: "日志类",
  sample_record: "样品类",
  report: "报告类",
  result_data: "数据结果类",
  other: "其它"
};

/**
 * 把数据类型键转换为中文标签。
 *
 * Args:
 *     value: 后端返回的数据类型键。
 *
 * Returns:
 *     中文标签；未收录的类型原样返回。
 */
function formatDataTypeLabel(value) {
  if (!value) return "unknown";
  return DATA_TYPE_LABELS[value] || value;
}

/**
 * 格式化文件大小。
 *
 * Args:
 *     value: 字节数。
 *
 * Returns:
 *     带单位的文件大小文本。
 */
function formatBytes(value) {
  const size = Number(value || 0);
  if (size < 1024) return `${size} B`;
  if (size < 1024 ** 2) return `${(size / 1024).toFixed(1)} KB`;
  if (size < 1024 ** 3) return `${(size / 1024 ** 2).toFixed(1)} MB`;
  return `${(size / 1024 ** 3).toFixed(1)} GB`;
}

/**
 * 格式化 ISO 时间文本。
 *
 * Args:
 *     value: 后端返回的时间文本。
 *
 * Returns:
 *     去掉时区和微秒后的短时间文本。
 */
/**
 * 提取接口请求失败原因。
 *
 * Args:
 *     error: 请求异常对象。
 *
 * Returns:
 *     可直接展示给用户的失败原因文本。
 */
function buildRequestErrorMessage(error) {
  const baseUrl = error?.config?.baseURL || "http://127.0.0.1:8000";
  const requestPath = error?.config?.url || "";
  const requestTarget = requestPath ? `${baseUrl}${requestPath}` : baseUrl;
  const detail = error?.response?.data?.detail;

  if (typeof detail === "string" && detail.trim()) {
    return `后端返回 ${error.response.status}：${detail}`;
  }
  if (error?.message === "Network Error") {
    return `无法连接 ${baseUrl}，请确认后端服务已启动。`;
  }
  if (error?.response?.status) {
    return `请求 ${requestTarget} 失败，HTTP ${error.response.status}。`;
  }
  if (typeof error?.message === "string" && error.message.trim()) {
    return `请求 ${requestTarget} 失败：${error.message}`;
  }
  return `请求 ${requestTarget} 失败，请检查后端服务状态。`;
}

/**
 * 规范资产列表项。
 *
 * Args:
 *     items: 后端返回的数据资产列表。
 *
 * Returns:
 *     表格可直接使用的资产列表。
 */
function normalizeAssets(items) {
  return items.map((item, index) => ({
    ...item,
    row_key: item.asset_id || `asset-${index}`,
    display_name: item.root_name || item.filename || item.asset_group_id || "未命名资产",
    file_count: Number(item.file_count || 0),
    total_size: Number(item.total_size || 0),
    upload_status: item.upload_status || "pending"
  }));
}

/**
 * 按分布数据生成下拉选项。
 *
 * Args:
 *     distribution: 概览接口返回的分布列表。
 *
 * Returns:
 *     Select 组件选项。
 */
function buildOptions(distribution) {
  return [
    { label: "全部类型", value: "all" },
    ...(distribution || []).map((item) => ({
      label: item.label || item.key,
      value: item.key
    }))
  ];
}

/**
 * 按设备分布数据生成设备下拉选项。
 *
 * 选项文字只保留设备名，选中后选择框里显示得更短；数量信息作为附加字段留给选项渲染使用。
 *
 * Args:
 *     distribution: 概览接口返回的设备分布列表。
 *
 * Returns:
 *     设备 Select 组件选项。
 */
function buildDeviceOptions(distribution) {
  return (distribution || []).map((item) => ({
    label: item.label || item.key,
    value: item.key,
    asset_count: item.asset_count,
    file_count: item.file_count
  }));
}

/**
 * 渲染设备下拉选项：设备名为主体，资产与文件数量为次要信息。
 *
 * Args:
 *     option: Select 传入的选项信息，data 字段为原始选项数据。
 *
 * Returns:
 *     设备选项节点。
 */
function renderDeviceOption(option) {
  const { asset_count: assetCount, file_count: fileCount } = option.data;
  return (
    <Space size={8}>
      <span>{option.label}</span>
      <Text type="secondary" style={{ fontSize: 12, whiteSpace: "nowrap" }}>
        {assetCount} 资产 / {fileCount} 文件
      </Text>
    </Space>
  );
}

/**
 * 把筛选表单中的入库时间范围转换为接口使用的 ISO 时间边界。
 *
 * 时间按天选择，起止日期会分别归一到当天的开始和结束，保证首尾两天的数据整天都命中。
 *
 * Args:
 *     filters: 筛选表单的取值。
 *
 * Returns:
 *     追加了 ingested_start / ingested_end 的筛选条件，未选择时间时对应字段为空。
 */
function withIngestedBounds(filters) {
  const [ingestedStart, ingestedEnd] = filters.ingested_range || [];
  return {
    ...filters,
    ingested_start: ingestedStart ? ingestedStart.startOf("day").toISOString() : undefined,
    ingested_end: ingestedEnd ? ingestedEnd.endOf("day").toISOString() : undefined
  };
}

/**
 * 生成批量下载压缩包的文件名，所选资产属于同一设备时带上设备 ID。
 *
 * Args:
 *     selectedAssets: 勾选的数据资产列表。
 *
 * Returns:
 *     形如 speclabos-{设备 ID|assets}-{时间戳}.zip 的文件名。
 */
function buildBatchZipName(selectedAssets) {
  const deviceIds = [...new Set(selectedAssets.map((item) => item.device_id).filter(Boolean))];
  const scope = deviceIds.length === 1 ? deviceIds[0] : "assets";
  return `speclabos-${scope}-${dayjs().format("YYYYMMDD-HHmmss")}.zip`;
}

/**
 * 构造环形图渐变背景。
 *
 * Args:
 *     items: 分布数据列表。
 *
 * Returns:
 *     CSS conic-gradient 背景值。
 */
function buildConicGradient(items) {
  const totalCount = (items || []).reduce((sum, item) => sum + Number(item.asset_count || 0), 0);
  if (!totalCount) return "#eef2f7";

  let cursor = 0;
  const slices = items.slice(0, CHART_COLORS.length).map((item, index) => {
    const start = cursor;
    const percent = (Number(item.asset_count || 0) / totalCount) * 100;
    cursor += percent;
    return `${CHART_COLORS[index]} ${start}% ${cursor}%`;
  });
  return `conic-gradient(${slices.join(", ")})`;
}

/**
 * 数据资产分布卡片。
 *
 * Args:
 *     title: 卡片标题。
 *     items: 分布数据列表。
 *
 * Returns:
 *     数据分布展示卡片。
 */
function DistributionCard({ title, items, labelFormatter }) {
  const totalCount = (items || []).reduce((sum, item) => sum + Number(item.asset_count || 0), 0);
  const visibleItems = (items || []).slice(0, CHART_COLORS.length);
  const formatLabel = labelFormatter || ((item) => item.label || item.key);
  return (
    <Card title={title} size="small" style={{ height: "100%" }}>
      {items?.length ? (
        <Space size={20} align="center" style={{ width: "100%" }}>
          <div
            style={{
              width: 132,
              height: 132,
              borderRadius: "50%",
              background: buildConicGradient(visibleItems),
              position: "relative",
              flex: "0 0 auto",
              boxShadow: "inset 0 0 0 1px rgba(15, 23, 42, 0.04)"
            }}
          >
            <div
              style={{
                position: "absolute",
                inset: 28,
                borderRadius: "50%",
                background: "#fff",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                flexDirection: "column"
              }}
            >
              <Text strong style={{ fontSize: 22 }}>{(items || []).length}</Text>
              <Text type="secondary" style={{ fontSize: 12 }}>类目数</Text>
            </div>
          </div>
          <Space direction="vertical" style={{ flex: 1, minWidth: 0 }} size={10}>
            {visibleItems.map((item, index) => (
              <Space key={item.key || item.label} style={{ width: "100%", justifyContent: "space-between" }}>
                <Space size={8} style={{ minWidth: 0 }}>
                  <span
                    style={{
                      width: 10,
                      height: 10,
                      borderRadius: "50%",
                      background: CHART_COLORS[index],
                      display: "inline-block",
                      flex: "0 0 auto"
                    }}
                  />
                  <Text ellipsis style={{ maxWidth: 160 }}>{formatLabel(item)}</Text>
                </Space>
                <Tooltip title={`资产 ${item.asset_count} · 文件 ${item.file_count}`}>
                  <Text type="secondary" style={{ whiteSpace: "nowrap" }}>
                    {item.asset_count}
                  </Text>
                </Tooltip>
              </Space>
            ))}
          </Space>
        </Space>
      ) : (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无分布数据" />
      )}
    </Card>
  );
}

/**
 * 数据概览统计卡片。
 *
 * Args:
 *     title: 指标标题。
 *     value: 指标值。
 *     icon: 指标图标。
 *     tooltip: 完整值提示。
 *
 * Returns:
 *     等高统计卡片。
 */
function OverviewStatCard({ title, value, icon, loading, tooltip }) {
  const content = (
    <Card loading={loading} style={{ height: "100%" }} bodyStyle={{ padding: 20 }}>
      <Statistic
        title={title}
        value={value || "--"}
        prefix={icon}
        valueStyle={{ fontSize: 24, lineHeight: 1.25, whiteSpace: "nowrap" }}
      />
    </Card>
  );
  return tooltip ? <Tooltip title={tooltip}>{content}</Tooltip> : content;
}

/**
 * SmartDataHub 数据概览页。
 *
 * Returns:
 *     展示数据资产概览、分布、筛选列表和文件明细。
 */
export default function SmartDataHubOverviewPage() {
  const [form] = Form.useForm();
  const [overview, setOverview] = useState(DEFAULT_OVERVIEW);
  const [assets, setAssets] = useState([]);
  const [total, setTotal] = useState(0);
  const [files, setFiles] = useState([]);
  const [selectedAsset, setSelectedAsset] = useState(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [overviewLoading, setOverviewLoading] = useState(false);
  const [assetsLoading, setAssetsLoading] = useState(false);
  const [filesLoading, setFilesLoading] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");
  const [selectedDeviceId, setSelectedDeviceId] = useState("");
  const [timeFiltered, setTimeFiltered] = useState(false);
  const [selectedRowKeys, setSelectedRowKeys] = useState([]);
  const [batchDownloading, setBatchDownloading] = useState(false);
  const [downloadingKey, setDownloadingKey] = useState("");

  const dataTypeOptions = useMemo(() => {
    const knownKeys = new Set(Object.keys(DATA_TYPE_LABELS));
    const extraKeys = (overview.data_type_distribution || [])
      .map((item) => item.key)
      .filter((key) => key && !knownKeys.has(key));
    return [
      ...Object.entries(DATA_TYPE_LABELS).map(([value, label]) => ({ value, label })),
      ...extraKeys.map((value) => ({ value, label: value }))
    ];
  }, [overview.data_type_distribution]);
  const deviceOptions = useMemo(
    () => buildDeviceOptions(overview.device_distribution),
    [overview.device_distribution]
  );
  const selectedAssets = useMemo(() => {
    const selectedKeySet = new Set(selectedRowKeys);
    return assets.filter((item) => selectedKeySet.has(item.row_key));
  }, [assets, selectedRowKeys]);

  const columns = [
    {
      title: "资产名称",
      dataIndex: "display_name",
      key: "display_name",
      render: (value, record) => (
        <div>
          <Text strong>{value}</Text>
          <br />
          <Text type="secondary" style={{ fontSize: 12 }}>
            {record.asset_group_id || record.asset_id}
          </Text>
        </div>
      )
    },
    {
      title: "数据类型",
      dataIndex: "data_type",
      key: "data_type",
      width: 120,
      render: (value) => <Tag color="blue">{formatDataTypeLabel(value)}</Tag>
    },
    { title: "设备", dataIndex: "device_id", key: "device_id", width: 160 },
    { title: "采集器", dataIndex: "collector_id", key: "collector_id", width: 160 },
    {
      title: "资产类型",
      dataIndex: "asset_kind",
      key: "asset_kind",
      width: 96,
      render: (value) => ASSET_KIND_LABELS[value] || ""
    },
    { title: "文件数", dataIndex: "file_count", key: "file_count", width: 80 },
    {
      title: "总大小",
      dataIndex: "total_size",
      key: "total_size",
      width: 100,
      render: (value) => formatBytes(value)
    },
    {
      title: "状态",
      dataIndex: "upload_status",
      key: "upload_status",
      width: 110,
      render: (value) => <StatusTag status={value} />
    },
    {
      title: "入库时间",
      dataIndex: "ingested_at",
      key: "ingested_at",
      width: 170,
      render: (value) => (
        <Tooltip title={value || "--"}>
          <span>{formatDateTime(value)}</span>
        </Tooltip>
      )
    },
    {
      title: "操作",
      key: "actions",
      width: 96,
      render: (_, record) => (
        <Space size={0}>
          <Tooltip title="下载资产文件">
            <Button
              type="text"
              size="small"
              icon={<DownloadOutlined />}
              loading={downloadingKey === `asset-${record.asset_id}`}
              onClick={(event) => {
                event.stopPropagation();
                handleDownloadAsset(record);
              }}
            />
          </Tooltip>
          {record.can_delete ? (
            <Tooltip title="删除资产及全部文件">
              <Button
                type="text"
                size="small"
                danger
                icon={<DeleteOutlined />}
                onClick={(event) => {
                  event.stopPropagation();
                  confirmDeleteAsset(record);
                }}
              />
            </Tooltip>
          ) : null}
        </Space>
      )
    }
  ];

  const fileColumns = [
    { title: "相对路径", dataIndex: "relative_path", key: "relative_path" },
    { title: "文件名", dataIndex: "filename", key: "filename", width: 180 },
    {
      title: "大小",
      dataIndex: "file_size",
      key: "file_size",
      width: 100,
      render: (value) => formatBytes(value)
    },
    { title: "类型", dataIndex: "content_type", key: "content_type", width: 170 },
    { title: "状态", dataIndex: "upload_status", key: "upload_status", width: 110 },
    {
      title: "操作",
      key: "actions",
      width: 100,
      render: (_, record) => (
        <Space size={0}>
          <Tooltip title="下载文件">
            <Button
              type="text"
              size="small"
              icon={<DownloadOutlined />}
              loading={downloadingKey === `file-${record.file_id}`}
              onClick={() => handleDownloadFile(record)}
            />
          </Tooltip>
          {record.can_delete ? (
            <Tooltip title="删除文件">
              <Button
                type="text"
                size="small"
                danger
                icon={<DeleteOutlined />}
                onClick={() => confirmDeleteFile(record)}
              />
            </Tooltip>
          ) : null}
        </Space>
      )
    }
  ];

  /**
   * 加载数据资产概览。
   */
  async function loadOverview() {
    setOverviewLoading(true);
    try {
      const data = await fetchDataAssetOverview();
      setOverview({ ...DEFAULT_OVERVIEW, ...data });
    } catch (error) {
      console.error("加载 SmartDataHub 概览失败", error);
      setOverview(DEFAULT_OVERVIEW);
      setLoadFailed(true);
      setErrorMessage(buildRequestErrorMessage(error));
    } finally {
      setOverviewLoading(false);
    }
  }

  /**
   * 加载数据资产列表。
   *
   * Args:
   *     filters: 查询筛选条件。
   */
  async function loadAssets(filters = form.getFieldsValue()) {
    setAssetsLoading(true);
    try {
      const response = await fetchDataAssets(withIngestedBounds({ ...DEFAULT_FILTERS, ...filters }));
      const nextAssets = normalizeAssets(response.items);
      setAssets(nextAssets);
      // 列表变化后剔除已不在结果中的勾选项，翻页后仍存在的勾选继续保留。
      setSelectedRowKeys((keys) => keys.filter((key) => nextAssets.some((item) => item.row_key === key)));
      setTotal(response.total);
      setLoadFailed(false);
      setErrorMessage("");
    } catch (error) {
      console.error("加载 SmartDataHub 数据资产失败", error);
      setAssets([]);
      setTotal(0);
      setLoadFailed(true);
      setErrorMessage(buildRequestErrorMessage(error));
    } finally {
      setAssetsLoading(false);
    }
  }

  /**
   * 刷新概览和资产列表。
   */
  function refreshAll() {
    loadOverview();
    loadAssets(form.getFieldsValue());
  }

  /**
   * 同步筛选提示依赖的状态：是否已选设备、是否已选入库时间范围。
   *
   * Args:
   *     values: 筛选表单的取值。
   */
  function syncFilterHint(values) {
    setSelectedDeviceId(values.device_id || "");
    setTimeFiltered(Boolean(values.ingested_range?.[0]));
  }

  /**
   * 打开资产详情抽屉。
   *
   * Args:
   *     asset: 当前选中的数据资产。
   */
  async function openAssetDetail(asset) {
    setSelectedAsset(asset);
    setDrawerOpen(true);
    setFiles([]);
    setFilesLoading(true);
    try {
      const items = await fetchDataAssetFiles(asset.asset_id);
      setFiles(items);
    } catch (error) {
      console.error("加载 SmartDataHub 文件明细失败", error);
      setFiles([]);
    } finally {
      setFilesLoading(false);
    }
  }

  /**
   * 下载资产：单文件资产直接下载原文件，多文件资产打包 zip 下载。
   *
   * Args:
   *     asset: 目标数据资产。
   */
  async function handleDownloadAsset(asset) {
    setDownloadingKey(`asset-${asset.asset_id}`);
    try {
      if (Number(asset.file_count) === 1) {
        const files = await fetchDataAssetFiles(asset.asset_id);
        const target = files[0];
        if (!target) {
          message.warning("该资产下没有可下载的文件");
          return;
        }
        await downloadDataAssetFile(target);
        message.success("文件已开始下载");
      } else {
        const zipName = `${asset.display_name || asset.asset_group_id || asset.asset_id}.zip`;
        await downloadDataAssetZip(asset, zipName);
        message.success("资产压缩包已开始下载");
      }
    } catch (error) {
      console.error("下载资产失败", error);
      message.error(buildRequestErrorMessage(error));
    } finally {
      setDownloadingKey("");
    }
  }

  /**
   * 批量下载勾选的数据资产：只勾选一个时沿用单资产下载，勾选多个时打包为一个 zip。
   */
  async function handleBatchDownload() {
    if (!selectedAssets.length) {
      message.warning("请先勾选要下载的数据资产");
      return;
    }
    if (selectedAssets.length === 1) {
      await handleDownloadAsset(selectedAssets[0]);
      return;
    }

    const tipKey = "batch-download-tip";
    setBatchDownloading(true);
    message.open({
      key: tipKey,
      type: "loading",
      content: `正在打包 ${selectedAssets.length} 个资产，请稍候…`
    });
    try {
      await downloadDataAssetsZip(
        selectedAssets.map((item) => item.asset_id),
        buildBatchZipName(selectedAssets)
      );
      message.open({ key: tipKey, type: "success", content: "压缩包已开始下载" });
    } catch (error) {
      console.error("批量下载数据资产失败", error);
      message.open({ key: tipKey, type: "error", content: buildRequestErrorMessage(error) });
    } finally {
      setBatchDownloading(false);
    }
  }

  /**
   * 弹出确认后删除整个数据资产及其全部文件。
   *
   * Args:
   *     asset: 目标数据资产。
   */
  function confirmDeleteAsset(asset) {
    Modal.confirm({
      title: "删除数据资产",
      content: `将永久删除资产「${asset.display_name}」及其 ${asset.file_count} 个文件，该操作不可恢复。`,
      okText: "删除",
      okButtonProps: { danger: true },
      cancelText: "取消",
      onOk: async () => {
        try {
          await deleteDataAsset(asset.asset_id);
          message.success("数据资产已删除");
          if (selectedAsset?.asset_id === asset.asset_id) {
            setDrawerOpen(false);
            setSelectedAsset(null);
          }
          refreshAll();
        } catch (error) {
          console.error("删除数据资产失败", error);
          message.error(buildRequestErrorMessage(error));
        }
      }
    });
  }

  /**
   * 下载单个数据文件到本地。
   *
   * Args:
   *     file: 目标数据文件。
   */
  async function handleDownloadFile(file) {
    setDownloadingKey(`file-${file.file_id}`);
    try {
      await downloadDataAssetFile(file);
      message.success("文件已开始下载");
    } catch (error) {
      console.error("下载数据文件失败", error);
      message.error(buildRequestErrorMessage(error));
    } finally {
      setDownloadingKey("");
    }
  }

  /**
   * 弹出确认后删除单个数据文件。
   *
   * Args:
   *     file: 目标数据文件。
   */
  function confirmDeleteFile(file) {
    Modal.confirm({
      title: "删除数据文件",
      content: `将永久删除文件「${file.filename || file.relative_path}」，该操作不可恢复。`,
      okText: "删除",
      okButtonProps: { danger: true },
      cancelText: "取消",
      onOk: async () => {
        try {
          await deleteDataAssetFile(file.file_id);
          message.success("数据文件已删除");
          if (selectedAsset) {
            await openAssetDetail(selectedAsset);
          }
          loadAssets(form.getFieldsValue());
          loadOverview();
        } catch (error) {
          console.error("删除数据文件失败", error);
          message.error(buildRequestErrorMessage(error));
        }
      }
    });
  }

  useEffect(() => {
    form.setFieldsValue(DEFAULT_FILTERS);
    syncFilterHint(DEFAULT_FILTERS);
    loadOverview();
    loadAssets(DEFAULT_FILTERS);
  }, []);

  return (
    <section className="page-section">
      <PageToolbar />
      {loadFailed && errorMessage ? (
        <Alert type="error" showIcon message="数据加载失败" description={errorMessage} style={{ marginBottom: 16 }} />
      ) : null}

      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        <Col xs={24} sm={12} lg={5}>
          <OverviewStatCard
            title="资产总数"
            value={overview.asset_count}
            icon={<DatabaseOutlined />}
            loading={overviewLoading}
          />
        </Col>
        <Col xs={24} sm={12} lg={5}>
          <OverviewStatCard
            title="文件总数"
            value={overview.file_count}
            icon={<FileSearchOutlined />}
            loading={overviewLoading}
          />
        </Col>
        <Col xs={24} sm={12} lg={5}>
          <OverviewStatCard
            title="存储总量"
            value={formatBytes(overview.total_size)}
            icon={<HddOutlined />}
            loading={overviewLoading}
          />
        </Col>
        <Col xs={24} sm={12} lg={5}>
          <OverviewStatCard title="接入设备数" value={overview.device_count} loading={overviewLoading} />
        </Col>
        <Col xs={24} sm={12} lg={4}>
          <OverviewStatCard title="采集器数" value={overview.collector_count} loading={overviewLoading} />
        </Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        <Col xs={24} lg={8}>
          <DistributionCard
            title="按数据类型分布"
            items={overview.data_type_distribution}
            labelFormatter={(item) => formatDataTypeLabel(item.key || item.label)}
          />
        </Col>
        <Col xs={24} lg={8}>
          <DistributionCard title="按设备分布" items={overview.device_distribution} />
        </Col>
        <Col xs={24} lg={8}>
          <DistributionCard title="按采集器分布" items={overview.collector_distribution} />
        </Col>
      </Row>

      <Card
        title="按设备查看数据资产"
        extra={
          <Space>
            <Button
              icon={<DownloadOutlined />}
              disabled={!selectedAssets.length}
              loading={batchDownloading}
              onClick={handleBatchDownload}
            >
              {`批量下载${selectedAssets.length ? `（${selectedAssets.length}）` : ""}`}
            </Button>
            <Button icon={<ReloadOutlined />} onClick={refreshAll}>
              刷新
            </Button>
          </Space>
        }
      >
        <Form
          form={form}
          className={FILTER_FORM_CLASS}
          layout="vertical"
          onFinish={loadAssets}
          onValuesChange={(_, values) => syncFilterHint(values)}
          style={{ display: "flex", flexWrap: "wrap", columnGap: 8, rowGap: 8, marginBottom: 12 }}
        >
          <Form.Item name="device_id" label="设备" style={FILTER_ITEM_STYLE}>
            <Select
              allowClear
              showSearch
              placeholder="全部"
              options={deviceOptions}
              optionFilterProp="label"
              optionRender={renderDeviceOption}
              popupMatchSelectWidth={false}
              style={{ width: FILTER_WIDTHS.device }}
            />
          </Form.Item>
          <Form.Item name="ingested_range" label="入库时间" style={FILTER_ITEM_STYLE}>
            <DatePicker.RangePicker
              allowClear
              locale={zhCN.DatePicker}
              classNames={{ popup: { root: INGESTED_RANGE_POPUP_CLASS } }}
              placeholder={["开始日期", "结束日期"]}
              presets={INGESTED_TIME_PRESETS}
              style={{ width: FILTER_WIDTHS.ingestedRange }}
            />
          </Form.Item>
          <Form.Item name="keyword" label="关键词" style={FILTER_ITEM_STYLE}>
            <Input
              allowClear
              placeholder="资产名/文件名/资产组"
              prefix={<SearchOutlined />}
              style={{ width: FILTER_WIDTHS.keyword }}
            />
          </Form.Item>
          <Form.Item name="collector_id" label="采集器ID" style={FILTER_ITEM_STYLE}>
            <Input allowClear placeholder="全部" style={{ width: FILTER_WIDTHS.collector }} />
          </Form.Item>
          <Form.Item name="data_type" label="数据类型" style={FILTER_ITEM_STYLE}>
            <Select
              allowClear
              placeholder="全部"
              options={dataTypeOptions}
              style={{ width: FILTER_WIDTHS.select }}
            />
          </Form.Item>
          <Form.Item name="asset_kind" label="资产类型" style={FILTER_ITEM_STYLE}>
            <Select
              allowClear
              placeholder="全部"
              options={ASSET_KIND_OPTIONS}
              style={{ width: FILTER_WIDTHS.select }}
            />
          </Form.Item>
          <Form.Item style={{ ...FILTER_ITEM_STYLE, marginLeft: "auto", alignSelf: "flex-end" }}>
            <Space>
              <Button htmlType="submit" type="primary">
                查询
              </Button>
              <Button
                onClick={() => {
                  form.setFieldsValue(DEFAULT_FILTERS);
                  syncFilterHint(DEFAULT_FILTERS);
                  loadAssets(DEFAULT_FILTERS);
                }}
              >
                重置
              </Button>
            </Space>
          </Form.Item>
        </Form>
        <Text type="secondary" style={{ display: "block", marginBottom: 12 }}>
          {selectedDeviceId || timeFiltered
            ? `当前筛选匹配 ${total} 条资产，表格最多展示 ${form.getFieldValue("limit") || DEFAULT_FILTERS.limit} 条。`
            : `请选择设备或入库时间查看对应数据资产；未选择时展示最近 ${form.getFieldValue("limit") || DEFAULT_FILTERS.limit} 条资产。`}
        </Text>
        <Table
          rowKey="row_key"
          rowSelection={{
            selectedRowKeys,
            onChange: (keys) => setSelectedRowKeys(keys)
          }}
          columns={columns}
          dataSource={assets}
          loading={assetsLoading}
          pagination={{ pageSize: 10, showSizeChanger: false }}
          scroll={{ x: 1200 }}
          locale={{ emptyText: <Empty description={loadFailed ? "数据资产接口暂不可用" : "暂无 SmartDataHub 数据资产"} /> }}
          onRow={(record) => ({
            onClick: () => openAssetDetail(record),
            style: { cursor: "pointer" }
          })}
        />
      </Card>

      <Drawer
        title={selectedAsset?.display_name || "数据资产详情"}
        open={drawerOpen}
        width={900}
        onClose={() => setDrawerOpen(false)}
        destroyOnClose
      >
        {selectedAsset ? (
          <Space direction="vertical" size={16} style={{ width: "100%" }}>
            <Descriptions bordered column={2} size="small" title="资产信息">
              <Descriptions.Item label="资产 ID" span={2}>{selectedAsset.asset_id}</Descriptions.Item>
              <Descriptions.Item label="资产组">{selectedAsset.asset_group_id || "--"}</Descriptions.Item>
              <Descriptions.Item label="数据类型">
                {formatDataTypeLabel(selectedAsset.data_type)}
              </Descriptions.Item>
              <Descriptions.Item label="设备 ID">{selectedAsset.device_id || "--"}</Descriptions.Item>
              <Descriptions.Item label="采集器ID">{selectedAsset.collector_id || "--"}</Descriptions.Item>
              <Descriptions.Item label="文件数">{selectedAsset.file_count}</Descriptions.Item>
              <Descriptions.Item label="总大小">{formatBytes(selectedAsset.total_size)}</Descriptions.Item>
              <Descriptions.Item label="数据集">{selectedAsset.dataset_id || "--"}</Descriptions.Item>
              <Descriptions.Item label="数据类目">{selectedAsset.category_id || "--"}</Descriptions.Item>
              <Descriptions.Item label="关联运行">
                {selectedAsset.workflow_run_id || selectedAsset.device_run_id || "--"}
              </Descriptions.Item>
              <Descriptions.Item label="关联实验">{selectedAsset.experiment_id || "--"}</Descriptions.Item>
              <Descriptions.Item label="采集人">{selectedAsset.operator || "--"}</Descriptions.Item>
              <Descriptions.Item label="入库时间">{formatDateTime(selectedAsset.ingested_at)}</Descriptions.Item>
            </Descriptions>

            <Descriptions bordered column={1} size="small" title="存储信息">
              <Descriptions.Item label="Bucket">{selectedAsset.storage_bucket || "--"}</Descriptions.Item>
              <Descriptions.Item label="Prefix">{selectedAsset.storage_prefix || "--"}</Descriptions.Item>
              <Descriptions.Item label="URI">{selectedAsset.storage_uri || "--"}</Descriptions.Item>
            </Descriptions>

            <Card title="文件清单" size="small">
              <Table
                rowKey="file_id"
                columns={fileColumns}
                dataSource={files}
                loading={filesLoading}
                pagination={{ pageSize: 8, showSizeChanger: false }}
                scroll={{ x: 900 }}
                locale={{ emptyText: <Empty description="暂无文件明细" /> }}
              />
            </Card>

            <Card title="元数据" size="small">
              <Paragraph copyable style={{ whiteSpace: "pre-wrap", marginBottom: 0 }}>
                {JSON.stringify(selectedAsset.metadata || {}, null, 2)}
              </Paragraph>
            </Card>
          </Space>
        ) : null}
      </Drawer>
    </section>
  );
}

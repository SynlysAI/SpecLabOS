import React, { useEffect, useState } from "react";
import { Alert, Button, Card, Col, Image, Input, message, Row, Space, Spin, Table, Tabs, Tag, Typography } from "antd";
import { ReloadOutlined } from "@ant-design/icons";

import DeviceDetailDrawer from "../components/DeviceDetailDrawer";
import PageToolbar from "../components/PageToolbar";
import StatusTag from "../components/StatusTag";
import { cancelDeviceAccess, fetchDevices, resolveDeviceImageUrl } from "../services/deviceApi";
import { formatDeviceAccessMode } from "../utils/deviceDisplay";

const { Text } = Typography;

const columns = [
  {
    title: "设备",
    key: "device",
    width: 400,
    render: (_, record) => (
      <Space size={12}>
        {record.image_url ? (
          <Image
            src={resolveDeviceImageUrl(record.image_url)}
            alt={record.name}
            width={40}
            height={40}
            style={{ borderRadius: 8, objectFit: "cover" }}
            preview={false}
          />
        ) : null}
        <Space direction="vertical" size={0}>
          <div style={{ display: "flex", alignItems: "center", gap: 6, minWidth: 0, maxWidth: "100%" }}>
            <Text
              strong
              ellipsis={{ tooltip: record.name }}
              style={{ maxWidth: 300, minWidth: 0, flexShrink: 1 }}
            >
              {record.name}
            </Text>
            {record.permission === "control" ? (
              <Tag color="green" bordered={false} style={{ flexShrink: 0 }}>可控</Tag>
            ) : (
              <Tag bordered={false} style={{ flexShrink: 0 }}>只读</Tag>
            )}
          </div>
          <span style={{ color: "#667085", fontSize: 12 }}>{record.device_type}</span>
        </Space>
      </Space>
    )
  },
  {
    title: "分类",
    dataIndex: "category",
    key: "category",
    width: 170,
    ellipsis: true
  },
  {
    title: "接入模式",
    dataIndex: "adapter_type",
    key: "adapter_type",
    width: 120,
    render: (value) => formatDeviceAccessMode(value)
  },
  {
    title: "状态",
    dataIndex: ["status_snapshot", "state"],
    key: "state",
    width: 90,
    render: (value) => <StatusTag status={value} />
  },
  {
    title: "最近心跳",
    key: "last_seen",
    width: 160,
    render: (_, record) => {
      const value =
        record.adapter_type === "smartaccess"
          ? record.status_snapshot?.last_heartbeat_at
          : record.status_snapshot?.updated_at;
      return <span style={{ whiteSpace: "nowrap" }}>{value || "暂无"}</span>;
    }
  },
  {
    title: "启用",
    dataIndex: "enabled",
    key: "enabled",
    width: 70,
    render: (value) => (value ? "是" : "否")
  }
];

const ACCESS_MODE_TABS = [
  { key: "all", label: "全部设备" },
  { key: "api", label: "API 接入" },
  { key: "smartaccess", label: "SmartAccess 接入" }
];

/**
 * 规范设备列表数据。
 *
 * Args:
 *     items: 原始设备列表。
 *
 * Returns:
 *     可直接供表格使用的设备列表。
 */
function normalizeDevices(items) {
  return items.map((item, index) => ({
    key: item.key || item.id || `device-${index}`,
    ...item
  }));
}

/**
 * 按接入模式筛选设备列表。
 *
 * Args:
 *     items: 已规范化的设备列表。
 *     activeTab: 当前选中的接入模式页签。
 *
 * Returns:
 *     与页签匹配的设备列表。
 */
function filterDevicesByAccessMode(items, activeTab) {
  if (activeTab === "smartaccess") {
    return items.filter((item) => item.adapter_type === "smartaccess");
  }
  if (activeTab === "api") {
    return items.filter((item) => item.adapter_type !== "smartaccess");
  }
  return items;
}

/**
 * 按关键字筛选设备列表。
 *
 * Args:
 *     items: 已规范化的设备列表。
 *     keyword: 用户输入的关键字。
 *
 * Returns:
 *     命中关键字的设备列表；关键字为空时返回原列表。
 */
function filterDevicesByKeyword(items, keyword) {
  const needle = keyword.trim().toLowerCase();
  if (!needle) {
    return items;
  }
  return items.filter((item) =>
    [item.name, item.category, item.device_type, item.location, item.published_by].some(
      (field) => String(field || "").toLowerCase().includes(needle)
    )
  );
}

/**
 * 设备监控页。
 *
 * Returns:
 *     展示设备监控表格、摘要卡片和详情抽屉。
 */
export default function DeviceMonitorPage() {
  const [devices, setDevices] = useState([]);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [selectedDevice, setSelectedDevice] = useState(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [loadError, setLoadError] = useState(false);
  const [activeAccessMode, setActiveAccessMode] = useState("all");
  const [keyword, setKeyword] = useState("");

  /**
   * 加载设备列表。
   *
   * Returns:
   *     无返回值。
   */
  async function loadDevices({ refreshStatus = false } = {}) {
    const setBusy = refreshStatus ? setRefreshing : setLoading;
    setBusy(true);
    try {
      const items = await fetchDevices({ refreshStatus });
      setDevices(normalizeDevices(items));
      setLoadError(false);
    } catch (error) {
      setLoadError(true);
      if (!devices.length) {
        setDevices([]);
      }
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    loadDevices({ refreshStatus: true });
  }, []);

  /**
   * 打开设备详情。
   *
   * Args:
   *     record: 当前点击的设备记录。
   *
   * Returns:
   *     无返回值。
   */
  function handleOpenDetail(record) {
    setSelectedDevice(record);
    setDrawerOpen(true);
  }

  /**
   * 取消 SmartAccess 设备接入。
   *
   * Args:
   *     record: 当前设备记录。
   */
  async function handleCancelAccess(record) {
    try {
      const result = await cancelDeviceAccess(record.key);
      message.success(
        result?.unpublished_templates
          ? `已取消接入，并下线 ${result.unpublished_templates} 个流程`
          : "已取消接入"
      );
      setDrawerOpen(false);
      setSelectedDevice(null);
      loadDevices({ refreshStatus: false });
    } catch (error) {
      message.error(error?.response?.data?.detail || "取消接入失败");
    }
  }

  const onlineCount = devices.filter(
    (item) => ["online", "running", "idle"].includes(item.status_snapshot?.state)
  ).length;
  const warningCount = devices.filter(
    (item) => ["warning", "error", "failed", "unknown"].includes(item.status_snapshot?.state)
  ).length;
  const visibleDevices = filterDevicesByKeyword(
    filterDevicesByAccessMode(devices, activeAccessMode),
    keyword
  );
  const accessTabs = ACCESS_MODE_TABS.map((tab) => ({
    ...tab,
    label: `${tab.label} (${filterDevicesByAccessMode(devices, tab.key).length})`
  }));
  const initialLoading = loading && !devices.length;

  return (
    <section className="page-section">
      <PageToolbar />
      {loadError ? (
        <Alert
          type="warning"
          showIcon
          message="设备接口请求失败，已保留当前设备列表；请检查后端服务或稍后刷新。"
          style={{ marginBottom: 16 }}
        />
      ) : null}
      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        <Col xs={24} md={8}>
          <Card size="small" title="设备总数" loading={loading && !devices.length}>
            <strong style={{ fontSize: 28 }}>{devices.length}</strong>
          </Card>
        </Col>
        <Col xs={24} md={8}>
          <Card size="small" title="在线设备" loading={loading && !devices.length}>
            <strong style={{ fontSize: 28 }}>{onlineCount}</strong>
          </Card>
        </Col>
        <Col xs={24} md={8}>
          <Card size="small" title="待处理异常" loading={loading && !devices.length}>
            <strong style={{ fontSize: 28 }}>{warningCount}</strong>
          </Card>
        </Col>
      </Row>
      <Card
        title="设备状态列表"
        extra={
          <Space>
            <Input
              allowClear
              placeholder="搜索设备名称 / 分类 / 位置 / 发布人"
              style={{ width: 220 }}
              value={keyword}
              onChange={(event) => setKeyword(event.target.value)}
            />
            <Button
              icon={<ReloadOutlined />}
              onClick={() => loadDevices({ refreshStatus: true })}
              loading={refreshing}
            >
              刷新状态
            </Button>
          </Space>
        }
      >
        <Tabs
          activeKey={activeAccessMode}
          items={accessTabs}
          onChange={setActiveAccessMode}
          style={{ marginBottom: 12 }}
        />
        <Spin spinning={initialLoading} tip="正在加载设备状态...">
          <Table
            rowKey="key"
            columns={columns}
            dataSource={visibleDevices}
            loading={refreshing}
            pagination={false}
            tableLayout="fixed"
            locale={{ emptyText: loadError ? "设备列表加载失败" : "暂无该接入模式设备" }}
            onRow={(record) => ({
              onClick: () => handleOpenDetail(record),
              style: { cursor: "pointer" }
            })}
          />
        </Spin>
      </Card>
      <DeviceDetailDrawer
        open={drawerOpen}
        device={selectedDevice}
        onClose={() => setDrawerOpen(false)}
        onCancelAccess={handleCancelAccess}
      />
    </section>
  );
}

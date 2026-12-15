import React, { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Button,
  Card,
  Empty,
  Form,
  Input,
  Popconfirm,
  Select,
  Space,
  Table,
  Tag,
  Typography,
  message,
} from "antd";
import {
  DeleteOutlined,
  EditOutlined,
  EyeOutlined,
  PlusOutlined,
  ReloadOutlined,
  RocketOutlined,
} from "@ant-design/icons";
import PageToolbar from "../components/PageToolbar";
import { fetchStationGroups } from "../services/agvApi";
import { fetchDevices } from "../services/deviceApi";
import {
  buildDemoTemplate,
  deleteMsTemplateVersion,
  listMsTemplates,
  saveMsTemplate,
} from "../services/multiStationStore";

const { Text } = Typography;

/** 工位群筛选项里“未选工站群”的取值。 */
const NO_GROUP = "none";
/** 工站群筛选项里“全部”的取值。 */
const ALL_GROUPS = "all";
/** 筛选表单的初始值。 */
const EMPTY_FILTERS = { keyword: "", group: ALL_GROUPS };

/**
 * 统计父图里各类节点的数量。
 *
 * Args:
 *     graph: 父图画布 JSON。
 *     type: 节点类型。
 *
 * Returns:
 *     该类型节点的数量。
 */
function countNodes(graph, type) {
  return (graph?.nodes || []).filter((node) => node.type === type).length;
}

/**
 * 取一条流程的完整地址（模板 ID 加版本），用于跳转画布。
 *
 * Args:
 *     record: 流程记录。
 *
 * Returns:
 *     不带模式后缀的画布地址。
 */
function canvasBase(record) {
  return `/multi-station-canvas/${encodeURIComponent(record.template_id)}/${encodeURIComponent(record.template_version)}`;
}

/**
 * 多工站调度列表页：新建、编辑、查看、删除、载入演示模板，布局与单设备工作流模板页一致。
 *
 * Returns:
 *     列表页面。
 */
export default function MultiStationTemplatesPage() {
  const navigate = useNavigate();
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(false);
  const [creating, setCreating] = useState(false);
  const [groupNames, setGroupNames] = useState({});
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  const [filterForm] = Form.useForm();

  /**
   * 重新读取流程列表与工站群名称。
   */
  function load() {
    setLoading(true);
    // 存储在浏览器本地，异步一下让加载态可见
    setTimeout(() => {
      setItems(listMsTemplates());
      setLoading(false);
    }, 120);
    fetchStationGroups()
      .then((groups) => {
        setGroupNames(Object.fromEntries((groups || []).map((group) => [group.group_id, group.name])));
      })
      .catch(() => {
        setGroupNames({});
      });
  }

  useEffect(() => {
    load();
  }, []);

  const groupOptions = useMemo(
    () => [
      { label: "全部工站群", value: ALL_GROUPS },
      ...Object.entries(groupNames).map(([value, label]) => ({ value, label })),
      { label: "未选工站群", value: NO_GROUP },
    ],
    [groupNames]
  );
  const visibleItems = useMemo(() => {
    const keyword = filters.keyword.trim().toLowerCase();
    return items.filter((record) => {
      if (filters.group === NO_GROUP && record.group_id) {
        return false;
      }
      if (filters.group !== ALL_GROUPS && filters.group !== NO_GROUP && record.group_id !== filters.group) {
        return false;
      }
      if (!keyword) {
        return true;
      }
      return [record.template_id, record.template_version, record.name]
        .join(" ")
        .toLowerCase()
        .includes(keyword);
    });
  }, [items, filters]);

  /**
   * 载入演示模板：挑两台可用的 API 设备组成一条父图。
   */
  async function handleLoadDemo() {
    setCreating(true);
    try {
      const devices = (await fetchDevices({ includeSmartAccess: true })).map((device) => ({
        ...device,
        kind: String(device.key || "").startsWith("smartaccess:") ? "smartaccess" : "api",
      }));
      const demo = buildDemoTemplate(devices);
      if (!demo) {
        message.warning("至少需要两台启用的 API 设备才能生成演示模板");
        return;
      }
      saveMsTemplate({ ...demo, template_version: `1.${Math.floor(Math.random() * 1000)}.0` });
      message.success(`已载入演示模板：${demo.name}`);
      load();
    } catch (error) {
      message.error("设备列表加载失败，无法生成演示模板");
    } finally {
      setCreating(false);
    }
  }

  const columns = useMemo(
    () => [
      {
        title: "模板 ID",
        dataIndex: "template_id",
        width: 162,
        render: (value) => <Text style={{ fontFamily: "Consolas, monospace" }}>{value}</Text>,
      },
      {
        title: "版本",
        dataIndex: "template_version",
        width: 70,
      },
      {
        title: "名称",
        dataIndex: "name",
        width: 130,
        ellipsis: true,
        render: (value, record) => value || record.template_id,
      },
      {
        title: "工站群",
        key: "group",
        width: 108,
        render: (_, record) =>
          record.group_id ? (
            <Tag color="cyan">{groupNames[record.group_id] || record.group_id}</Tag>
          ) : (
            <Tag>未选（演示）</Tag>
          ),
      },
      {
        title: "流程构成",
        key: "composition",
        width: 198,
        render: (_, record) => (
          <Space size={4} wrap>
            <Tag color="blue">{countNodes(record.graph, "station")} 个工站</Tag>
            <Tag color="orange">{countNodes(record.graph, "agv")} 次 AGV 转运</Tag>
            {countNodes(record.graph, "warehouse") ? <Tag color="gold">{countNodes(record.graph, "warehouse")} 个仓库</Tag> : null}
            {countNodes(record.graph, "confirm") ? <Tag color="purple">含人工确认</Tag> : null}
          </Space>
        ),
      },
      {
        title: "子流程",
        key: "subflows",
        width: 112,
        render: (_, record) => {
          const stations = (record.graph?.nodes || []).filter((node) => node.type === "station");
          const configured = stations.filter(
            (node) => record.subgraphs?.[node.id]?.graph?.nodes?.length
          );
          return (
            <Text title="已配置子流程的工站数 / 工站总数">
              {configured.length} / {stations.length} 已配置
            </Text>
          );
        },
      },
      {
        title: "更新时间",
        dataIndex: "updated_at",
        width: 160,
        render: (value) => (value ? new Date(value).toLocaleString("zh-CN", { hour12: false }) : "--"),
      },
      {
        title: "操作",
        key: "actions",
        width: 202,
        render: (_, record) => (
          <Space size={0}>
            <Button type="link" size="small" icon={<EditOutlined />} onClick={() => navigate(`${canvasBase(record)}/edit`)}>
              编辑
            </Button>
            <Button type="link" size="small" icon={<EyeOutlined />} onClick={() => navigate(`${canvasBase(record)}/view`)}>
              查看
            </Button>
            <Popconfirm
              title="删除这个版本？"
              description="只删除该版本，其它版本不受影响。"
              onConfirm={() => {
                deleteMsTemplateVersion(record.template_id, record.template_version);
                message.success("已删除");
                load();
              }}
            >
              <Button type="link" danger size="small" icon={<DeleteOutlined />}>
                删除
              </Button>
            </Popconfirm>
          </Space>
        ),
      },
    ],
    [navigate, groupNames]
  );

  return (
    <section className="page-section">
      <PageToolbar />
      <div style={{ marginBottom: 16 }}>
        <Text type="secondary">
          多工站调度：用父图编排设备工站、AGV 转运与等待/人工确认，设备工站可下钻进入子图，编排该工站内部的单设备流程。
        </Text>
      </div>
      <Card
        title="多工站流程"
        extra={
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <Button
              type="primary"
              icon={<PlusOutlined />}
              onClick={() => navigate("/multi-station-canvas/new")}
            >
              新建多工站流程
            </Button>
            <Button icon={<RocketOutlined />} loading={creating} onClick={handleLoadDemo}>
              载入演示模板
            </Button>
            <Form
              form={filterForm}
              layout="inline"
              initialValues={EMPTY_FILTERS}
              onFinish={(values) => setFilters({ keyword: values.keyword || "", group: values.group || ALL_GROUPS })}
            >
              <Form.Item name="keyword" style={{ marginBottom: 0 }}>
                <Input allowClear placeholder="搜索流程 ID 或名称" style={{ width: 200 }} />
              </Form.Item>
              <Form.Item name="group" style={{ marginBottom: 0 }}>
                <Select options={groupOptions} style={{ width: 150 }} />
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
                      setFilters(EMPTY_FILTERS);
                      load();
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
          rowKey={(record) => `${record.template_id}@${record.template_version}`}
          columns={columns}
          dataSource={visibleItems}
          loading={loading}
          pagination={{ pageSize: 8, showSizeChanger: false }}
          scroll={{ x: 1142 }}
          locale={{
            emptyText: (
              <Empty
                description={
                  <Space direction="vertical" align="center">
                    <span>还没有多工站流程</span>
                    <Text type="secondary" style={{ fontSize: 12 }}>
                      原型阶段流程保存在当前浏览器；接入真实调度后端后换成服务端存储
                    </Text>
                  </Space>
                }
              />
            ),
          }}
        />
      </Card>
    </section>
  );
}

import React, { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Button, Card, Empty, Popconfirm, Space, Table, Tag, Typography, message } from "antd";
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

const { Text, Title } = Typography;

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
 * 多工站调度模板列表页：新建、编辑、查看、删除与载入演示模板。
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

  /**
   * 重新读取模板列表与工站群名称。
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

  const columns = useMemo(
    () => [
      {
        title: "名称",
        dataIndex: "name",
        render: (value, record) => (
          <Space direction="vertical" size={0}>
            <Text strong>{value || record.template_id}</Text>
            <Text type="secondary" style={{ fontSize: 12 }}>
              {record.template_id}@{record.template_version}
            </Text>
          </Space>
        ),
      },
      {
        title: "工站群",
        key: "group",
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
        render: (_, record) => (
          <Space size={4} wrap>
            <Tag color="blue">{countNodes(record.graph, "station")} 个工站</Tag>
            <Tag color="orange">{countNodes(record.graph, "agv")} 次 AGV 转运</Tag>
            {countNodes(record.graph, "confirm") ? <Tag color="purple">含人工确认</Tag> : null}
          </Space>
        ),
      },
      {
        title: "子流程",
        key: "subflows",
        render: (_, record) => {
          const stations = (record.graph?.nodes || []).filter((node) => node.type === "station");
          const configured = stations.filter((node) => record.subgraphs?.[node.id]?.graph?.nodes?.length);
          return `${configured.length} / ${stations.length} 个工站已配置`;
        },
      },
      {
        title: "备注",
        dataIndex: "remark",
        ellipsis: true,
        render: (value) => value || "--",
      },
      {
        title: "更新时间",
        dataIndex: "updated_at",
        width: 180,
        render: (value) => (value ? new Date(value).toLocaleString("zh-CN", { hour12: false }) : "--"),
      },
      {
        title: "操作",
        key: "actions",
        width: 260,
        render: (_, record) => (
          <Space size={4}>
            <Button
              size="small"
              type="link"
              icon={<EditOutlined />}
              onClick={() =>
                navigate(
                  `/multi-station-canvas/${encodeURIComponent(record.template_id)}/${encodeURIComponent(record.template_version)}/edit`
                )
              }
            >
              编辑
            </Button>
            <Button
              size="small"
              type="link"
              icon={<EyeOutlined />}
              onClick={() =>
                navigate(
                  `/multi-station-canvas/${encodeURIComponent(record.template_id)}/${encodeURIComponent(record.template_version)}`
                )
              }
            >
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
              <Button size="small" type="link" danger icon={<DeleteOutlined />}>
                删除
              </Button>
            </Popconfirm>
          </Space>
        ),
      },
    ],
    [navigate, groupNames]
  );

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

  return (
    <section className="page-section">
      <PageToolbar />
      <div className="ms-list-head">
        <div>
          <Title level={5} style={{ marginBottom: 4 }}>
            多工站调度
          </Title>
          <Text type="secondary">
            用父图编排多个设备工站、AGV 转运与等待/人工确认；设备工站可下钻进入子图，编排该工站内部的单设备流程。
          </Text>
        </div>
        <Space>
          <Button
            icon={<RocketOutlined />}
            loading={creating}
            onClick={handleLoadDemo}
          >
            载入演示模板
          </Button>
          <Button icon={<ReloadOutlined />} onClick={load} />
          <Button type="primary" icon={<PlusOutlined />} onClick={() => navigate("/multi-station-canvas/new")}>
            新建多工站流程
          </Button>
        </Space>
      </div>
      <Card bordered={false}>
        <Table
          rowKey={(record) => `${record.template_id}@${record.template_version}`}
          columns={columns}
          dataSource={items}
          loading={loading}
          pagination={false}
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

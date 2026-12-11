import React, { useEffect, useState } from "react";
import { Button, Card, Empty, Form, Input, Select, Space, Table, Tag, Typography } from "antd";
import { ReloadOutlined } from "@ant-design/icons";
import { useNavigate } from "react-router-dom";

import PageToolbar from "../components/PageToolbar";
import StatusTag from "../components/StatusTag";
import { fetchWorkflowRuns } from "../services/workflowApi";

const { Text } = Typography;

const EMPTY_FILTERS = { keyword: "", status: "all", source: "all" };

const STATUS_OPTIONS = [
  { label: "全部状态", value: "all" },
  { label: "等待中", value: "pending" },
  { label: "排队中", value: "queued" },
  { label: "已接收", value: "accepted" },
  { label: "运行中", value: "running" },
  { label: "已完成", value: "success" },
  { label: "失败", value: "failed" },
  { label: "阻塞", value: "blocked" },
  { label: "已拒绝", value: "rejected" },
  { label: "已取消", value: "cancelled" },
];

const SOURCE_OPTIONS = [
  { label: "全部接入方式", value: "all" },
  { label: "API 接入", value: "speclabos" },
  { label: "SmartAccess 接入", value: "smartaccess" },
];

const SOURCE_LABELS = { speclabos: "API 接入", smartaccess: "SmartAccess 接入" };

const columns = [
  { title: "任务编号", dataIndex: "run_id", key: "run_id" },
  { title: "工作流名称", dataIndex: "workflow_name", key: "workflow_name" },
  {
    title: "接入方式",
    dataIndex: "source",
    key: "source",
    render: (value) => (
      <Tag color={value === "speclabos" ? "geekblue" : "blue"}>
        {SOURCE_LABELS[value] || value}
      </Tag>
    ),
  },
  {
    title: "目标设备",
    dataIndex: "device_key",
    key: "device_key",
    render: (value) => value || "--",
  },
  {
    title: "执行端",
    dataIndex: "smartaccess_node_id",
    key: "smartaccess_node_id",
    render: (value) => value || "--",
  },
  {
    title: "状态",
    dataIndex: "status",
    key: "status",
    render: (value) => <StatusTag status={value} />,
  },
  {
    title: "进度",
    dataIndex: "current_step_index",
    key: "current_step_index",
    render: (value, record) => `${value}/${record.total_steps || value}`,
  },
  {
    title: "模板",
    dataIndex: "template_id",
    key: "template_id",
    render: (value, record) =>
      value ? `${value}@${record.template_version || ""}` : "--",
  },
  { title: "启动时间", dataIndex: "started_at", key: "started_at" },
];

/**
 * 任务运行页：API 接入与 SmartAccess 接入的任务放在同一个列表里。
 *
 * Returns:
 *     任务运行列表与筛选栏。
 */
export default function WorkflowRunsPage() {
  const navigate = useNavigate();
  const [form] = Form.useForm();
  const [runs, setRuns] = useState([]);
  const [loading, setLoading] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);

  /**
   * 加载运行记录列表。
   *
   * Args:
   *     filters: 当前筛选条件。
   */
  async function loadRuns(filters = form.getFieldsValue()) {
    setLoading(true);
    try {
      const items = await fetchWorkflowRuns(filters);
      setRuns(items);
      setLoadFailed(false);
    } catch (error) {
      setRuns([]);
      setLoadFailed(true);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    form.setFieldsValue(EMPTY_FILTERS);
    loadRuns(EMPTY_FILTERS);
  }, []);

  return (
    <section className="page-section">
      <PageToolbar />
      <Text type="secondary" style={{ display: "block", marginBottom: 16 }}>
        查看由工作流模板发起的任务记录，API 接入与 SmartAccess 接入都在这里。
      </Text>
      <Card
        title="任务运行"
        extra={
          <Form form={form} layout="inline" onFinish={loadRuns}>
            <Form.Item name="keyword" style={{ marginBottom: 0 }}>
              <Input allowClear placeholder="搜索任务编号或工作流名称" style={{ width: 220 }} />
            </Form.Item>
            <Form.Item name="status" style={{ marginBottom: 0 }}>
              <Select options={STATUS_OPTIONS} style={{ width: 140 }} />
            </Form.Item>
            <Form.Item name="source" style={{ marginBottom: 0 }}>
              <Select options={SOURCE_OPTIONS} style={{ width: 170 }} />
            </Form.Item>
            <Form.Item style={{ marginBottom: 0 }}>
              <Space>
                <Button htmlType="submit" type="primary">
                  查询
                </Button>
                <Button
                  icon={<ReloadOutlined />}
                  onClick={() => {
                    form.resetFields();
                    form.setFieldsValue(EMPTY_FILTERS);
                    loadRuns(EMPTY_FILTERS);
                  }}
                >
                  重置
                </Button>
              </Space>
            </Form.Item>
          </Form>
        }
      >
        <Table
          rowKey="run_id"
          columns={columns}
          dataSource={runs}
          loading={loading}
          pagination={{ pageSize: 8, showSizeChanger: false }}
          locale={{
            emptyText: loadFailed ? (
              <Empty description="任务接口暂不可用" />
            ) : (
              <Empty description="暂无任务记录" />
            ),
          }}
          onRow={(record) => ({
            onClick: () => navigate(`/runs/${record.run_id}`),
            style: { cursor: "pointer" },
          })}
        />
      </Card>
    </section>
  );
}

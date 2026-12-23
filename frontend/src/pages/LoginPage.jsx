import React, { useState } from "react";
import { Alert, Button, Card, Divider, Form, Input, Modal, Typography, message } from "antd";
import { Link, useLocation, useNavigate } from "react-router-dom";

import { useAuth } from "../auth/AuthContext";

const { Text, Title } = Typography;

/**
 * 登录页面。
 *
 * Returns:
 *     统一账号密码登录表单，以及 OpenEVA 账号登录入口。
 */
export default function LoginPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const { loading, signIn, signInWithPlane } = useAuth();
  const from = location.state?.from?.pathname || "/";
  const [planeOpen, setPlaneOpen] = useState(false);
  const [planeSubmitting, setPlaneSubmitting] = useState(false);
  const [planeForm] = Form.useForm();

  /**
   * 提交登录表单。
   *
   * Args:
   *     values: 表单字段值。
   */
  const handleSubmit = async (values) => {
    try {
      await signIn(values.username.trim(), values.password);
      message.success("登录成功");
      navigate(from, { replace: true });
    } catch (error) {
      message.error(error.response?.data?.detail || "登录失败，请检查账号密码");
    }
  };

  /**
   * 提交 OpenEVA 账号登录表单。
   *
   * Args:
   *     values: 表单字段值。
   */
  const handlePlaneSubmit = async (values) => {
    setPlaneSubmitting(true);
    try {
      await signInWithPlane(values.email.trim(), values.password);
      message.success("登录成功");
      setPlaneOpen(false);
      planeForm.resetFields();
      navigate(from, { replace: true });
    } catch (error) {
      message.error(error.response?.data?.detail || "OpenEVA 登录失败，请检查邮箱和密码");
    } finally {
      setPlaneSubmitting(false);
    }
  };

  /**
   * 关闭 OpenEVA 登录弹窗。
   */
  const closePlaneModal = () => {
    setPlaneOpen(false);
    planeForm.resetFields();
  };

  return (
    <main className="auth-page">
      <section className="auth-hero">
        <div className="auth-brand-mark">
          <img src="/JG-logo.png" alt="JG Logo" />
        </div>
        <Title level={1} className="auth-title">
          SpecLabOS
        </Title>
        <Text className="auth-subtitle">
          使用 AI4MS 统一门户账号登录实验管理平台
        </Text>
      </section>
      <Card className="auth-card">
        <Title level={3} className="auth-card-title">
          账号登录
        </Title>
        <Alert
          showIcon
          type="info"
          className="auth-tip"
          message="已从 AI4MS 门户进入时会自动免登录；也可以在这里手动登录。"
        />
        <Form layout="vertical" onFinish={handleSubmit} requiredMark={false}>
          <Form.Item
            label="用户名"
            name="username"
            rules={[{ required: true, message: "请输入用户名" }]}
          >
            <Input size="large" placeholder="请输入 AI4MS 用户名" autoComplete="username" />
          </Form.Item>
          <Form.Item
            label="密码"
            name="password"
            rules={[{ required: true, message: "请输入密码" }]}
          >
            <Input.Password
              size="large"
              placeholder="请输入密码"
              autoComplete="current-password"
            />
          </Form.Item>
          <Button
            type="primary"
            htmlType="submit"
            size="large"
            block
            loading={loading}
            className="auth-submit"
          >
            登录
          </Button>
        </Form>
        <Divider plain className="auth-divider">
          或
        </Divider>
        <Button size="large" block className="auth-plane-entry" onClick={() => setPlaneOpen(true)}>
          用 OpenEVA 账号登录
        </Button>
        <Text type="secondary" className="auth-switch">
          还没有账号？<Link to="/register">使用邀请码注册</Link>
        </Text>
      </Card>
      <Modal
        open={planeOpen}
        title="用 OpenEVA 账号登录"
        onCancel={closePlaneModal}
        footer={null}
        maskClosable={!planeSubmitting}
      >
        <Alert
          showIcon
          type="info"
          className="auth-tip"
          message="使用 OpenEVA 平台的邮箱和密码登录，首次登录会自动创建本平台账号。"
        />
        <Form
          form={planeForm}
          layout="vertical"
          onFinish={handlePlaneSubmit}
          requiredMark={false}
        >
          <Form.Item
            label="邮箱"
            name="email"
            rules={[
              { required: true, message: "请输入 OpenEVA 账号邮箱" },
              { type: "email", message: "请输入正确的邮箱格式" }
            ]}
          >
            <Input
              size="large"
              placeholder="请输入 OpenEVA 账号邮箱"
              autoComplete="username"
            />
          </Form.Item>
          <Form.Item
            label="密码"
            name="password"
            rules={[{ required: true, message: "请输入密码" }]}
          >
            <Input.Password
              size="large"
              placeholder="请输入 OpenEVA 账号密码"
              autoComplete="current-password"
            />
          </Form.Item>
          <Button
            type="primary"
            htmlType="submit"
            size="large"
            block
            loading={planeSubmitting}
            className="auth-submit"
          >
            登录
          </Button>
        </Form>
      </Modal>
    </main>
  );
}

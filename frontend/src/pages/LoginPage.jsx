import React, { useState } from "react";
import { Alert, Button, Card, Form, Input, Tabs, Typography, message } from "antd";
import { Link, useLocation, useNavigate } from "react-router-dom";

import { useAuth } from "../auth/AuthContext";

const { Text, Title } = Typography;

// 两种登录方式各自的表单字段，切换页签时用来清掉字段级报错
const PORTAL_FIELDS = ["username", "password"];
const PLANE_FIELDS = ["email", "password"];

/**
 * 登录页面。
 *
 * Returns:
 *     统一门户账号与 OpenEVA 账号两个页签的登录表单。
 */
export default function LoginPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const { loading, signIn, signInWithPlane } = useAuth();
  const from = location.state?.from?.pathname || "/";
  const [mode, setMode] = useState("portal");
  const [planeSubmitting, setPlaneSubmitting] = useState(false);
  const [portalForm] = Form.useForm();
  const [planeForm] = Form.useForm();

  /**
   * 清掉两种登录方式上一次的报错提示，保留已填内容。
   */
  const clearErrors = () => {
    message.destroy();
    portalForm.setFields(PORTAL_FIELDS.map((name) => ({ name, errors: [] })));
    planeForm.setFields(PLANE_FIELDS.map((name) => ({ name, errors: [] })));
  };

  /**
   * 切换登录方式页签。
   *
   * Args:
   *     nextMode: 目标页签标识。
   */
  const handleModeChange = (nextMode) => {
    setMode(nextMode);
    clearErrors();
  };

  /**
   * 提交统一门户账号登录表单。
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
      navigate(from, { replace: true });
    } catch (error) {
      message.error(error.response?.data?.detail || "OpenEVA 登录失败，请检查邮箱和密码");
    } finally {
      setPlaneSubmitting(false);
    }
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
        <Tabs
          activeKey={mode}
          onChange={handleModeChange}
          items={[
            {
              key: "portal",
              label: "统一门户账号",
              forceRender: true,
              children: (
                <>
                  <Alert
                    showIcon
                    type="info"
                    className="auth-tip"
                    message="已从 AI4MS 门户进入时会自动免登录；也可以在这里手动登录。"
                  />
                  <Form
                    form={portalForm}
                    layout="vertical"
                    onFinish={handleSubmit}
                    requiredMark={false}
                  >
                    <Form.Item
                      label="用户名"
                      name="username"
                      rules={[{ required: true, message: "请输入用户名" }]}
                    >
                      <Input
                        size="large"
                        placeholder="请输入 AI4MS 用户名"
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
                  <Text type="secondary" className="auth-switch">
                    还没有账号？<Link to="/register">使用邀请码注册</Link>
                  </Text>
                </>
              )
            },
            {
              key: "plane",
              label: "OpenEVA 账号",
              forceRender: true,
              children: (
                <>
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
                </>
              )
            }
          ]}
        />
      </Card>
    </main>
  );
}

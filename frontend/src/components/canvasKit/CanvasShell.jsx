import React from "react";
import { Button, Space } from "antd";
import { ArrowLeftOutlined, CheckCircleFilled, ExclamationCircleOutlined } from "@ant-design/icons";
import "./canvas-kit.css";

/**
 * 画布页外壳：标题条、工具栏、主体（节点库加画布）与底部校验条。
 *
 * Args:
 *     props.onBack: 点「返回」的回调。
 *     props.crumb: 标题条里的面包屑文字。
 *     props.badge: 标题条右侧的徽标，通常是模板 ID 加版本。
 *     props.title: 工具栏里的标题。
 *     props.meta: 标题旁的说明，如设备名。
 *     props.toolbar: 工具栏右侧的按钮组。
 *     props.alert: 标题下方的整行提示，不需要时传 null。
 *     props.palette: 左侧节点库，不需要时传 null。
 *     props.validation: 底部校验条 { status, text, onClick }，status 取 ok、issues、pending；不需要时传 null。
 *     props.children: 中间的画布。
 *
 * Returns:
 *     画布页外壳元素。
 */
export default function CanvasShell({
  onBack,
  crumb,
  badge,
  title,
  meta,
  toolbar,
  alert,
  palette,
  validation,
  children,
}) {
  return (
    <div className="sa-canvas-page">
      <header className="sa-canvas-header">
        <div className="sa-canvas-header__strip">
          <Button
            className="sa-canvas-header__back"
            type="text"
            size="small"
            icon={<ArrowLeftOutlined />}
            onClick={onBack}
          >
            返回
          </Button>
          <span className="sa-canvas-header__crumb">{crumb}</span>
          <div className="sa-canvas-header__spacer" />
          {badge}
        </div>
        <div className="sa-canvas-toolbar">
          <div className="sa-canvas-toolbar__heading">
            <span className="sa-canvas-toolbar__title" title={title}>
              {title}
            </span>
            {meta ? <span className="sa-canvas-toolbar__meta">{meta}</span> : null}
          </div>
          <div className="sa-canvas-header__spacer" />
          <Space size={8}>{toolbar}</Space>
        </div>
      </header>
      {alert}
      <div className="sa-canvas-body">
        {palette}
        <main className="sa-canvas-canvas">{children}</main>
      </div>
      {validation ? (
        <div
          className={`sa-canvas-validation${validation.status === "issues" ? " has-issues" : ""}`}
          role="status"
          style={{ cursor: validation.status === "issues" ? "pointer" : "default" }}
          onClick={validation.onClick}
        >
          {validation.status === "issues" ? (
            <ExclamationCircleOutlined />
          ) : validation.status === "ok" ? (
            <CheckCircleFilled />
          ) : null}
          {validation.text}
        </div>
      ) : null}
    </div>
  );
}

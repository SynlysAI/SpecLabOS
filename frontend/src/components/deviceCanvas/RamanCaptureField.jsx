import React, { useEffect, useState } from "react";
import { Alert, Button, Col, Input, InputNumber, Row, Segmented, Space } from "antd";
import { LoadingOutlined } from "@ant-design/icons";
import { useCanvasActions } from "../canvasKit/canvasContext";
import { runDeviceTask } from "../../services/deviceApi";
import { JsonField } from "./SchemaFields";

const DEFAULTS = {
  explore_time: 5,
  integer: 1,
  power_type: 2,
  laser: 20,
  grating_index: 1,
  center_wave: 724.75,
};
const FOCUS_DEFAULTS = { rt: 8000, rb: 5000, s: 3 };
const CALLBACK_URL = "http://127.0.0.1:8099/raman/jy/callback";
const FIELDS = [
  ["explore_time", "曝光时间"],
  ["integer", "积分次数"],
  ["power_type", "功率类型"],
  ["laser", "激光功率"],
  ["grating_index", "光栅"],
  ["center_wave", "中心波长"],
];
const NUMBER_STYLE = { width: "100%" };

/**
 * Raman 采集任务 capture 参数的专用表单：表单与 JSON 两种输入方式，
 * 带默认采集参数与回调地址，并提供编排时试对焦的按钮。
 *
 * Args:
 *     props.value: capture 参数当前值。
 *     props.onChange: 值变化回调。
 *     props.disabled: 只读时为 true。
 *
 * Returns:
 *     表单元素。
 */
export default function RamanCaptureField({ value, onChange, disabled = false }) {
  const actions = useCanvasActions() || {};
  const deviceKey = actions.deviceKey;
  const current = value !== null && typeof value === "object" ? value : {};
  const [mode, setMode] = useState("form");
  const [focusing, setFocusing] = useState(false);
  const [focusResult, setFocusResult] = useState(null);

  // 值为空时把默认采集参数和回调地址写回，保证默认值会随节点保存并下发；只在挂载时补，后续以用户输入为准。
  useEffect(() => {
    if (disabled) {
      return;
    }
    if (current && Object.keys(current).length > 0) {
      return;
    }
    onChange({ ...DEFAULTS, callback_url: CALLBACK_URL });
  }, []);

  /**
   * 更新一个采集参数，同时补齐默认值与回调地址。
   *
   * Args:
   *     name: 参数名。
   *     next: 新值；清空（null/undefined）时删掉这个键而不是存空值。
   */
  function setField(name, next) {
    const merged = { ...DEFAULTS, ...current };
    if (next === null || next === undefined) {
      delete merged[name];
    } else {
      merged[name] = next;
    }
    onChange({ ...merged, callback_url: CALLBACK_URL });
  }

  /** 编排时试对焦：同步执行一个镜头对焦任务，不影响画布内容。 */
  async function handleStartFocus() {
    setFocusing(true);
    setFocusResult(null);
    try {
      const outcome = await runDeviceTask(deviceKey, "camera_focus", FOCUS_DEFAULTS);
      setFocusResult(outcome.result);
    } catch (error) {
      setFocusResult({
        code: -1,
        msg: error?.response?.data?.detail || error.message || "对焦请求失败",
      });
    } finally {
      setFocusing(false);
    }
  }

  return (
    <div className="dc-nested" style={{ width: "100%" }}>
      <Segmented
        block
        size="small"
        disabled={disabled}
        value={mode}
        options={[
          { label: "表单输入", value: "form" },
          { label: "JSON 输入", value: "json" },
        ]}
        onChange={(nextMode) => {
          setMode(nextMode);
          if (nextMode === "form" && !disabled) {
            onChange({ ...DEFAULTS, ...current, callback_url: CALLBACK_URL });
          }
        }}
      />
      <Space direction="vertical" size={8} style={{ width: "100%", marginTop: 8 }}>
        {mode === "form" ? (
          <Row gutter={[8, 8]}>
            {FIELDS.map(([name, label]) => (
              <Col key={name} span={12}>
                <div className="dc-hint">{label}</div>
                <InputNumber
                  size="small"
                  disabled={disabled}
                  style={NUMBER_STYLE}
                  value={current[name] ?? DEFAULTS[name]}
                  onChange={(next) => setField(name, next)}
                />
              </Col>
            ))}
            <Col span={24}>
              <div className="dc-hint">回调地址</div>
              <Input size="small" disabled value={CALLBACK_URL} />
            </Col>
          </Row>
        ) : (
          <JsonField
            minRows={6}
            maxRows={14}
            value={value}
            onChange={onChange}
            disabled={disabled}
            placeholder="请输入 capture 的 JSON 内容"
          />
        )}
        <Button
          size="small"
          type="primary"
          icon={focusing ? <LoadingOutlined /> : null}
          disabled={focusing || disabled || !deviceKey}
          onClick={handleStartFocus}
        >
          {focusing ? "对焦中…" : "镜头对焦"}
        </Button>
        {focusResult ? (
          <Alert
            type={focusResult.code === 0 ? "success" : "error"}
            message={
              focusResult.msg || (focusResult.code === 0 ? "对焦完成" : "对焦失败")
            }
            showIcon
          />
        ) : null}
      </Space>
    </div>
  );
}

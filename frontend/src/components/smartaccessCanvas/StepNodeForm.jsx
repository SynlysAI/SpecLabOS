import React, { useState } from "react";
import { Button, Input, InputNumber, Radio, Select, Switch, Tooltip } from "antd";
import { PictureOutlined } from "@ant-design/icons";
import AnchorPreviewModal from "./AnchorPreviewModal";
import IncrementRuleDialog from "./IncrementRuleDialog";
import { OCR_MATCH_MODES } from "./nodeLibrary";
import { anchorsForView, deviceViews } from "./canvasModel";
import { useCanvasActions } from "../canvasKit/canvasContext";

const EXPECTED_TEXT_MODES = ["contains", "equals", "regex"];
const NUMBER_STYLE = { width: "100%" };

/**
 * 动作节点的配置表单：按动作显示适用字段。
 *
 * Args:
 *     props.type: 动作类型。
 *     props.data: 节点数据。
 *     props.onChange: 字段变化回调，参数为增量补丁。
 *     props.disabled: 只读时为 true。
 *
 * Returns:
 *     表单元素。
 */
export default function StepNodeForm({ type, data, onChange, disabled = false }) {
  const [ruleOpen, setRuleOpen] = useState(false);
  const [previewOpen, setPreviewOpen] = useState(false);
  const { anchors, viewImages } = useCanvasActions();
  const safe = data || {};
  const viewId = safe.viewId || "main";
  const views = deviceViews(anchors);
  const anchorOptions = anchorsForView(anchors, viewId).map((item) => ({
    value: String(item.id),
    label: String(item.id),
  }));
  const hasViewImages = Object.keys(viewImages || {}).length > 0;
  const isWait = type === "wait";
  const isIncrementing = type === "type" && safe.inputMode === "incrementing";

  /**
   * 更新一个字段。
   *
   * Args:
   *     field: 画布字段名。
   *     value: 新值。
   */
  function set(field, value) {
    onChange({ [field]: value });
  }

  /**
   * 在预览里点选锚点：视图与锚点一起写回节点。
   *
   * Args:
   *     nextViewId: 锚点所在的视图 ID。
   *     anchorId: 锚点 ID。
   */
  function pickAnchor(nextViewId, anchorId) {
    onChange({ viewId: nextViewId, anchorId });
  }

  return (
    <div className="sa-canvas-form">
      {!isWait && (
        <>
          <Field label="视图">
            <div className="sa-canvas-inline">
              <Select
                size="small"
                disabled={disabled}
                value={viewId}
                options={views.map((item) => ({ value: item, label: item }))}
                onChange={(value) => set("viewId", value)}
                style={NUMBER_STYLE}
              />
              <Tooltip
                title={
                  hasViewImages
                    ? "查看该视图的截图与锚点位置"
                    : "该设备未上传视图截图，请在站端重新发布"
                }
              >
                <Button
                  className="sa-canvas-inline__btn"
                  size="small"
                  aria-label="预览视图截图"
                  icon={<PictureOutlined />}
                  disabled={!hasViewImages}
                  onClick={() => setPreviewOpen(true)}
                />
              </Tooltip>
            </div>
          </Field>
          <Field label="锚点">
            <Select
              size="small"
              disabled={disabled}
              showSearch
              optionFilterProp="label"
              value={safe.anchorId}
              options={anchorOptions}
              placeholder="选择锚点"
              onChange={(value) => set("anchorId", value)}
              style={NUMBER_STYLE}
              notFoundContent={<span style={{ fontSize: 12 }}>该视图没有锚点</span>}
            />
          </Field>
        </>
      )}
      {type === "type" && (
        <>
          <Field label="输入模式">
            <Radio.Group
              size="small"
              disabled={disabled}
              value={safe.inputMode || "free"}
              options={[
                { label: "自由输入", value: "free" },
                { label: "递增式", value: "incrementing" },
              ]}
              onChange={(event) => set("inputMode", event.target.value)}
            />
          </Field>
          {isIncrementing && (
            <Field label="递增规则">
              <Button size="small" disabled={disabled} onClick={() => setRuleOpen(true)}>
                配置…
              </Button>
            </Field>
          )}
          <Field label={isIncrementing ? "输入值模板（可选）" : "输入值"}>
            <Input
              size="small"
              disabled={disabled}
              value={safe.value ?? ""}
              placeholder="可用 {input}、{date} 占位"
              onChange={(event) => set("value", event.target.value)}
            />
          </Field>
        </>
      )}
      {type === "hotkey" && (
        <Field label="快捷键">
          <Input
            size="small"
            disabled={disabled}
            value={safe.value ?? ""}
            placeholder="例如 ctrl+v"
            onChange={(event) => set("value", event.target.value)}
          />
        </Field>
      )}
      {type === "ocr" && (
        <>
          <Field label="匹配方式">
            <Select
              size="small"
              disabled={disabled}
              value={safe.matchMode || "not_empty"}
              options={OCR_MATCH_MODES}
              onChange={(value) => set("matchMode", value)}
              style={NUMBER_STYLE}
            />
          </Field>
          <Field label="期望文本">
            <Input
              size="small"
              disabled={disabled}
              value={safe.expectedText ?? ""}
              placeholder={EXPECTED_TEXT_MODES.includes(safe.matchMode) ? "必填" : "选填"}
              onChange={(event) => set("expectedText", event.target.value)}
            />
          </Field>
          <Field label="超时（秒）">
            <InputNumber
              size="small"
              disabled={disabled}
              min={0}
              max={3600}
              value={safe.timeoutSeconds ?? 10}
              onChange={(value) => set("timeoutSeconds", value)}
              style={NUMBER_STYLE}
            />
          </Field>
          <Field label="轮询间隔（秒）">
            <InputNumber
              size="small"
              disabled={disabled}
              min={0.1}
              max={60}
              step={0.1}
              value={safe.pollIntervalSeconds ?? 0.5}
              onChange={(value) => set("pollIntervalSeconds", value)}
              style={NUMBER_STYLE}
            />
          </Field>
        </>
      )}
      {isWait ? (
        <Field label="等待时长（秒）">
          <InputNumber
            size="small"
            disabled={disabled}
            min={0.1}
            max={3600}
            value={safe.waitSeconds ?? 1}
            onChange={(value) => set("waitSeconds", value)}
            style={NUMBER_STYLE}
          />
        </Field>
      ) : (
        <>
          <Field label="动作后等待（秒）">
            <InputNumber
              size="small"
              disabled={disabled}
              min={0}
              max={3600}
              value={safe.waitSeconds ?? 1}
              onChange={(value) => set("waitSeconds", value)}
              style={NUMBER_STYLE}
            />
          </Field>
          <Field label="执行前确认">
            <Switch
              size="small"
              disabled={disabled}
              checked={Boolean(safe.requiresConfirmation)}
              onChange={(value) => set("requiresConfirmation", value)}
            />
          </Field>
        </>
      )}
      <IncrementRuleDialog
        open={ruleOpen}
        initialValue={safe.incrementRule}
        onCancel={() => setRuleOpen(false)}
        onOk={(rule) => {
          set("incrementRule", rule);
          setRuleOpen(false);
        }}
      />
      <AnchorPreviewModal
        open={previewOpen}
        viewId={viewId}
        anchors={anchors}
        viewImages={viewImages}
        selectedAnchorId={safe.anchorId}
        readOnly={disabled}
        onCancel={() => setPreviewOpen(false)}
        onPick={pickAnchor}
      />
    </div>
  );
}

/**
 * 表单的一行：左侧字段名，右侧控件。
 *
 * Args:
 *     props.label: 字段名。
 *     props.children: 控件。
 *
 * Returns:
 *     一行表单。
 */
function Field({ label, children }) {
  return (
    <div className="sa-canvas-field">
      <span className="sa-canvas-field__label">{label}</span>
      <span className="sa-canvas-field__control">{children}</span>
    </div>
  );
}

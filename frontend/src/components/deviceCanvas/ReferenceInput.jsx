import React from "react";
import { Button, Dropdown, Input, InputNumber } from "antd";

const FULL_WIDTH = { width: "100%" };
const DEFAULT_TEXTAREA_AUTOSIZE = { minRows: 4, maxRows: 10 };

/**
 * 可插入参数引用的输入框。
 * 支持单行文本（text）、多行长文本（textarea）与数字（number）；
 * 数字字段的值一旦含引用占位符就切成文本框，避免被数字框拦住。
 * 清空输入框等于删掉这个参数，不给设备留下空字符串或 null。
 *
 * Args:
 *     props.kind: text、textarea 或 number。
 *     props.value: 当前值。
 *     props.onChange: 值变化回调。
 *     props.disabled: 只读时为 true。
 *     props.references: 可引用的前序步骤，每项含 stepId、title、insert。
 *     props.min: 数字下限。
 *     props.max: 数字上限。
 *     props.placeholder: 占位提示。
 *
 * Returns:
 *     输入框元素；有可引用的步骤时附带「引用」按钮。
 */
export default function ReferenceInput({
  kind = "text",
  value,
  onChange,
  disabled = false,
  references = [],
  min,
  max,
  placeholder,
}) {
  const isReference = typeof value === "string" && value.includes("${");
  const numeric = kind === "number" && !isReference;
  const multiline = kind === "textarea";
  const menuItems = references.map((item) => ({
    key: item.stepId,
    label: `${item.stepId} · ${item.title}`,
  }));

  const control = numeric ? (
    <InputNumber
      size="small"
      disabled={disabled}
      style={FULL_WIDTH}
      value={value}
      min={min}
      max={max}
      placeholder={placeholder}
      onChange={(next) => onChange(next ?? undefined)}
    />
  ) : multiline ? (
    <Input.TextArea
      size="small"
      disabled={disabled}
      style={FULL_WIDTH}
      autoSize={DEFAULT_TEXTAREA_AUTOSIZE}
      value={value ?? ""}
      placeholder={placeholder}
      allowClear
      onChange={(event) =>
        onChange(event.target.value === "" ? undefined : event.target.value)
      }
    />
  ) : (
    <Input
      size="small"
      disabled={disabled}
      style={FULL_WIDTH}
      value={value ?? ""}
      placeholder={placeholder}
      allowClear
      onChange={(event) =>
        onChange(event.target.value === "" ? undefined : event.target.value)
      }
    />
  );

  if (disabled || !menuItems.length) {
    return control;
  }

  const refButton = (
    <Dropdown
      menu={{
        items: menuItems,
        onClick: ({ key }) => {
          const item = references.find((entry) => entry.stepId === key);
          if (!item) {
            return;
          }
          const base = value === undefined || value === null ? "" : String(value);
          onChange(`${base}${item.insert}`);
        },
      }}
      trigger={["click"]}
    >
      <Button size="small" className="dc-ref-input__btn" title="引用前序步骤的结果">
        引用
      </Button>
    </Dropdown>
  );

  if (multiline) {
    return (
      <div className="dc-ref-textarea">
        {control}
        <div className="dc-ref-textarea__actions">{refButton}</div>
      </div>
    );
  }

  return (
    <div className="dc-ref-input">
      {control}
      {refButton}
    </div>
  );
}

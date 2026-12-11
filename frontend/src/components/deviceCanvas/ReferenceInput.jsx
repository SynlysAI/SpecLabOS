import React from "react";
import { Button, Dropdown, Input, InputNumber } from "antd";

const FULL_WIDTH = { width: "100%" };

/**
 * 可插入参数引用的输入框。字符串用文本框；数字先用数字框，值一旦是引用就切成文本框，
 * 这样引用前序步骤结果的情况不会被数字框拦住。清空输入框等于删掉这个参数，
 * 与旧编排页不下发空值的做法一致，也不会给设备留下空字符串或 null。
 *
 * Args:
 *     props.kind: text 或 number。
 *     props.value: 当前值。
 *     props.onChange: 值变化回调。
 *     props.disabled: 只读时为 true。
 *     props.references: 可引用的前序步骤，每项含 stepId、title、insert。
 *     props.min: 数字下限。
 *     props.max: 数字上限。
 *     props.placeholder: 占位提示。
 *
 * Returns:
 *     输入框元素；有可引用的步骤时右侧带「引用」按钮。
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

  return (
    <div className="dc-ref-input">
      {control}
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
    </div>
  );
}

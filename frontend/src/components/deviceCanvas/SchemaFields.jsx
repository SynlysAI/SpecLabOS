import React, { useEffect, useRef, useState } from "react";
import { Input, Select, Switch, Tooltip } from "antd";
import { getPath, joinPath } from "./valueUtils";
import ReferenceInput from "./ReferenceInput";

/** 对象最多嵌套的层数：根、一层、二层；更深的改用 JSON 输入。 */
const MAX_OBJECT_DEPTH = 2;
const FULL_WIDTH = { width: "100%" };
const LONG_TEXT_NAME_PATTERN = /(plan|script|content|prompt|template|sql|code|body|note|description)$/i;
const LONG_TEXT_DESC_PATTERN = /(方案文本|多行|脚本|正文|模板文本)/;

/**
 * 把值转成 JSON 文本；空值返回空串，字符串原样返回。
 *
 * Args:
 *     value: 任意参数值。
 *
 * Returns:
 *     文本框里显示的文本。
 */
function stringify(value) {
  if (value === undefined || value === null || value === "") {
    return "";
  }
  return typeof value === "string" ? value : JSON.stringify(value, null, 2);
}

/**
 * 判断字符串字段是否适合渲染为多行大文本框。
 *
 * Args:
 *     name: 字段名。
 *     definition: 字段的 JSON Schema。
 *
 * Returns:
 *     需要多行文本输入框时返回 true。
 */
function isLongTextField(name, definition) {
  if (!definition || definition.type !== "string" || Array.isArray(definition.enum)) {
    return false;
  }
  if (
    definition.format === "textarea" ||
    definition.ui_widget === "textarea" ||
    definition["x-widget"] === "textarea"
  ) {
    return true;
  }
  if (typeof definition.maxLength === "number" && definition.maxLength > 100) {
    return true;
  }
  return (
    LONG_TEXT_NAME_PATTERN.test(String(name || "")) ||
    LONG_TEXT_DESC_PATTERN.test(String(definition.description || ""))
  );
}

/**
 * 判断字段是否需要上下布局以占满整行宽度。
 *
 * Args:
 *     name: 字段名。
 *     definition: 字段的 JSON Schema。
 *     hasOverride: 是否有专用复合覆盖组件。
 *
 * Returns:
 *     需要上下布局占满整行时返回 true。
 */
function shouldStackField(name, definition, hasOverride) {
  if (hasOverride) {
    return true;
  }
  if (!definition || Array.isArray(definition.enum)) {
    return false;
  }
  if (isLongTextField(name, definition)) {
    return true;
  }
  return (
    definition.type === "array" ||
    definition.type === "object" ||
    !["boolean", "number", "integer", "string"].includes(definition.type)
  );
}

/**
 * JSON 文本框：失焦时解析，解析成功才把值写回，解析失败标红并保留输入。
 * 使用自适应高度与等宽字体，便于阅读与编辑结构化参数。
 *
 * Args:
 *     props.value: 当前值。
 *     props.onChange: 值变化回调。
 *     props.disabled: 只读时为 true。
 *     props.placeholder: 占位提示。
 *     props.minRows: 最小行数，默认 4。
 *     props.maxRows: 最大行数，默认 12。
 *
 * Returns:
 *     JSON 文本框元素。
 */
export function JsonField({
  value,
  onChange,
  disabled = false,
  placeholder = "输入 JSON",
  minRows = 4,
  maxRows = 12,
}) {
  const [text, setText] = useState(() => stringify(value));
  const [invalid, setInvalid] = useState(false);
  const lastEmitted = useRef(undefined);

  useEffect(() => {
    // 外部改了值才同步到文本框；自己刚写回的不覆盖，避免打断输入。
    const nextText = stringify(value);
    if (nextText !== lastEmitted.current) {
      setText(nextText);
      setInvalid(false);
    }
  }, [value]);

  /** 失焦时解析文本。 */
  function handleBlur() {
    const trimmed = text.trim();
    if (!trimmed) {
      lastEmitted.current = "";
      onChange(undefined);
      setInvalid(false);
      return;
    }
    try {
      const parsed = JSON.parse(trimmed);
      lastEmitted.current = stringify(parsed);
      onChange(parsed);
      setInvalid(false);
    } catch (error) {
      setInvalid(true);
    }
  }

  return (
    <Input.TextArea
      size="small"
      className="dc-json-textarea"
      autoSize={{ minRows, maxRows }}
      disabled={disabled}
      value={text}
      placeholder={placeholder}
      status={invalid ? "error" : undefined}
      onChange={(event) => setText(event.target.value)}
      onBlur={handleBlur}
    />
  );
}

/**
 * 表单的一行：短字段左右排布，宽控件（多行文本、JSON、嵌套对象、专用表单）上下排布占满整行。
 *
 * Args:
 *     props.label: 字段名。
 *     props.required: 必填时为 true，字段名前标红。
 *     props.description: 字段说明，悬停显示。
 *     props.stacked: 为 true 时上下排布，控件占满整行。
 *     props.children: 控件。
 *
 * Returns:
 *     一行表单。
 */
export function Field({ label, required, description, stacked = false, children }) {
  return (
    <div className={`sa-canvas-field${stacked ? " is-stacked" : ""}`}>
      <span className="sa-canvas-field__label">
        {required ? <span className="dc-required">*</span> : null}
        <Tooltip title={description}>{label}</Tooltip>
      </span>
      <span className="sa-canvas-field__control">{children}</span>
    </div>
  );
}

/**
 * 按参数定义选控件：枚举用下拉，布尔用开关，数字与短字符串用可引用的单行输入框，
 * 长文本用多行文本框，基本类型数组用标签输入，写明了字段的对象在深度允许时递归渲染，
 * 其余用 JSON 文本框。
 *
 * Args:
 *     definition: 字段的 JSON Schema。
 *     current: 当前值。
 *     setValue: 写值的函数。
 *     context: 渲染所需的上下文，含 name、disabled、references、onChange、depth、path、required。
 *
 * Returns:
 *     控件元素。
 */
function renderControl(definition, current, setValue, context) {
  const { disabled, references, name } = context;
  if (Array.isArray(definition.enum)) {
    return (
      <Select
        size="small"
        disabled={disabled}
        style={FULL_WIDTH}
        value={current}
        allowClear={!context.required}
        options={definition.enum.map((option) => ({ value: option, label: String(option) }))}
        onChange={(next) => setValue(next)}
      />
    );
  }
  switch (definition.type) {
    case "boolean":
      return (
        <Switch
          size="small"
          disabled={disabled}
          checked={Boolean(current)}
          onChange={(next) => setValue(next)}
        />
      );
    case "number":
    case "integer":
      return (
        <ReferenceInput
          kind="number"
          value={current}
          onChange={setValue}
          disabled={disabled}
          references={references}
          min={definition.minimum}
          max={definition.maximum}
          placeholder={definition.description}
        />
      );
    case "string":
      return (
        <ReferenceInput
          kind={isLongTextField(name, definition) ? "textarea" : "text"}
          value={current}
          onChange={setValue}
          disabled={disabled}
          references={references}
          placeholder={definition.description}
        />
      );
    case "array": {
      const itemType = definition.items?.type;
      const items = Array.isArray(current) ? current : [];
      if (itemType === "string") {
        return (
          <Select
            mode="tags"
            size="small"
            disabled={disabled}
            style={FULL_WIDTH}
            value={items}
            placeholder={definition.description}
            onChange={(next) => setValue(next)}
          />
        );
      }
      if (itemType === "number" || itemType === "integer") {
        return (
          <Select
            mode="tags"
            size="small"
            disabled={disabled}
            style={FULL_WIDTH}
            value={items.map(String)}
            placeholder={definition.description}
            onChange={(next) =>
              setValue(
                next.map((item) =>
                  item.trim() !== "" && !Number.isNaN(Number(item)) ? Number(item) : item
                )
              )
            }
          />
        );
      }
      return (
        <JsonField
          value={current}
          onChange={setValue}
          disabled={disabled}
          placeholder={definition.description ? `${definition.description}（JSON 数组）` : "输入 JSON 数组"}
        />
      );
    }
    case "object": {
      // 没写字段的对象没有可展开的输入项，整项交给 JSON 文本框；否则这一项填不了
      const properties = definition.properties;
      const hasFields =
        properties &&
        typeof properties === "object" &&
        !Array.isArray(properties) &&
        Object.keys(properties).length > 0;
      if (hasFields && context.depth < MAX_OBJECT_DEPTH) {
        const objectValue =
          current !== null && typeof current === "object" && !Array.isArray(current)
            ? current
            : {};
        return (
          <div className="dc-nested" style={FULL_WIDTH}>
            <SchemaFields
              schema={definition}
              value={objectValue}
              onChange={(childPath, next) =>
                context.onChange(`${context.path}.${childPath}`, next)
              }
              disabled={disabled}
              references={references}
              depth={context.depth + 1}
            />
          </div>
        );
      }
      return (
        <JsonField
          value={current}
          onChange={setValue}
          disabled={disabled}
          placeholder={definition.description ? `${definition.description}（JSON 对象）` : "输入 JSON 对象"}
        />
      );
    }
    default:
      return <JsonField value={current} onChange={setValue} disabled={disabled} />;
  }
}

/**
 * 按 JSON Schema 渲染参数表单。
 *
 * Args:
 *     props.schema: JSON Schema，类型为 object。
 *     props.value: 当前参数对象。
 *     props.onChange: 参数变化回调，参数是（参数路径，新值）。
 *     props.disabled: 只读时为 true。
 *     props.references: 可引用的前序步骤；为空时不显示引用按钮。
 *     props.overrides: 按参数路径覆盖渲染的组件映射，键是根级参数路径。
 *     props.depth: 当前嵌套深度，由递归渲染时传入。
 *
 * Returns:
 *     表单元素。
 */
export default function SchemaFields({
  schema,
  value,
  onChange,
  disabled = false,
  references = [],
  overrides = {},
  depth = 0,
}) {
  const properties = schema?.properties || {};
  const required = new Set(schema?.required || []);
  const entries = Object.entries(properties);

  if (!entries.length) {
    return <div className="dc-hint">{schema?.description || "这一项没有需要填写的字段"}</div>;
  }

  return (
    <>
      {entries.map(([name, definition]) => {
        const path = joinPath("", name);
        const current = getPath(value, name);
        const isRequired = required.has(name);
        const setValue = (next) => onChange(path, next);
        const Override = overrides[path];
        const stacked = shouldStackField(name, definition, Boolean(Override));
        return (
          <Field
            key={path}
            label={name}
            required={isRequired}
            description={definition.description}
            stacked={stacked}
          >
            {Override ? (
              <Override value={current} onChange={setValue} disabled={disabled} />
            ) : (
              renderControl(definition, current, setValue, {
                name,
                disabled,
                references,
                onChange,
                depth,
                path,
                required: isRequired,
              })
            )}
          </Field>
        );
      })}
    </>
  );
}

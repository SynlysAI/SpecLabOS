import React, { useEffect, useRef, useState } from "react";
import { Input, Select, Switch, Tooltip } from "antd";
import { getPath, joinPath } from "./valueUtils";
import ReferenceInput from "./ReferenceInput";

/** 对象最多嵌套的层数：根、一层、二层；更深的改用 JSON 输入。 */
const MAX_OBJECT_DEPTH = 2;
const FULL_WIDTH = { width: "100%" };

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
 * JSON 文本框：失焦时解析，解析成功才把值写回，解析失败标红并保留输入。
 *
 * Args:
 *     props.value: 当前值。
 *     props.onChange: 值变化回调。
 *     props.disabled: 只读时为 true。
 *     props.placeholder: 占位提示。
 *     props.rows: 行数，默认 3。
 *
 * Returns:
 *     JSON 文本框元素。
 */
export function JsonField({ value, onChange, disabled = false, placeholder = "输入 JSON", rows = 3 }) {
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
      rows={rows}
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
 * 表单的一行：左侧字段名，右侧控件。
 *
 * Args:
 *     props.label: 字段名。
 *     props.required: 必填时为 true，字段名前标红。
 *     props.description: 字段说明，悬停显示。
 *     props.children: 控件。
 *
 * Returns:
 *     一行表单。
 */
export function Field({ label, required, description, children }) {
  return (
    <div className="sa-canvas-field">
      <span className="sa-canvas-field__label">
        {required ? <span className="dc-required">*</span> : null}
        <Tooltip title={description}>{label}</Tooltip>
      </span>
      <span className="sa-canvas-field__control">{children}</span>
    </div>
  );
}

/**
 * 按参数定义选控件：枚举用下拉，布尔用开关，数字与字符串用可引用的输入框，
 * 基本类型数组用标签输入，写明了字段的对象在深度允许时递归渲染，其余用 JSON 文本框。
 *
 * Args:
 *     definition: 字段的 JSON Schema。
 *     current: 当前值。
 *     setValue: 写值的函数。
 *     context: 渲染所需的上下文，含 disabled、references、overrides、onChange、depth、path、required。
 *
 * Returns:
 *     控件元素。
 */
function renderControl(definition, current, setValue, context) {
  const { disabled, references } = context;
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
        />
      );
    case "string":
      return (
        <ReferenceInput
          kind="text"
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
      return <JsonField value={current} onChange={setValue} disabled={disabled} />;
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
      return <JsonField value={current} onChange={setValue} disabled={disabled} />;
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
        return (
          <Field
            key={path}
            label={name}
            required={isRequired}
            description={definition.description}
          >
            {Override ? (
              <Override value={current} onChange={setValue} disabled={disabled} />
            ) : (
              renderControl(definition, current, setValue, {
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

import React, { useEffect, useState } from "react";
import { Form, Input, Modal, Radio, Typography } from "antd";
import "./canvas-kit.css";

const { Text } = Typography;

const TEMPLATE_ID_PATTERN = /^[\p{L}\p{N}_\-]{2,64}$/u;
const TEMPLATE_VERSION_PATTERN = /^(?!\.\.?$)[A-Za-z0-9_.\-]{1,32}$/;
/** 选择覆盖当前版本时的固定提示：不查运行记录，只说明覆盖对历史运行的影响。 */
const OVERWRITE_HINT = "历史运行保留步骤快照，但跳回模板会显示新内容";

/**
 * 按名称生成模板 ID：保留中英文、数字、-、_，其余换成 -。
 *
 * Args:
 *     name: 工作流名称。
 *
 * Returns:
 *     模板 ID；名称里没有可用字符时回退为带时间戳的默认值。
 */
function slugify(name) {
  const cleaned = String(name || "")
    .replace(/[^\p{L}\p{N}_-]/gu, "-")
    .replace(/-+/g, "-")
    .replace(/^-|-$/g, "");
  return cleaned.slice(0, 64) || `workflow-${Date.now()}`;
}

/**
 * 计算下一个版本：三段数字版本升补丁号，其余追加 .1。
 *
 * Args:
 *     version: 当前版本。
 *
 * Returns:
 *     建议的下一个版本。
 */
export function bumpVersion(version) {
  const parts = String(version || "").split(".");
  if (parts.length === 3 && parts.every((part) => /^\d+$/.test(part))) {
    parts[2] = String(Number(parts[2]) + 1);
    return parts.join(".");
  }
  return `${version}.1`;
}

/**
 * 保存弹窗：填写名称、模板 ID、版本与备注。
 *
 * 编辑已有版本时默认保存为新版本；开启 allowOverwrite 后可切换为「覆盖当前版本」，
 * 此时版本号固定为当前版本，版本输入框隐藏。
 *
 * Args:
 *     props.open: 是否显示。
 *     props.isNew: 是否按新模板保存（新建或另存）；为 false 时模板 ID 不可改。
 *     props.template: 另存或编辑时参照的模板详情，可为空。
 *     props.saving: 保存中。
 *     props.idExtra: 模板 ID 输入框下方的补充说明。
 *     props.versionExtra: 版本输入框下方的补充说明。
 *     props.allowOverwrite: 编辑已有版本时是否提供「覆盖当前版本」选项，默认关闭。
 *     props.onCancel: 取消回调。
 *     props.onOk: 确认回调，参数为表单值与 overwrite 标记。
 *
 * Returns:
 *     弹窗元素。
 */
export default function SaveTemplateDialog({
  open,
  isNew,
  template,
  saving,
  idExtra,
  versionExtra,
  allowOverwrite = false,
  onCancel,
  onOk,
}) {
  const [form] = Form.useForm();
  const [idTouched, setIdTouched] = useState(false);
  const [saveMode, setSaveMode] = useState("new");
  const canOverwrite = !isNew && allowOverwrite && Boolean(template?.template_version);
  const overwriting = canOverwrite && saveMode === "overwrite";

  useEffect(() => {
    if (!open) {
      return;
    }
    setIdTouched(false);
    setSaveMode("new");
    if (isNew) {
      form.setFieldsValue({
        name: template?.name ? `${template.name}副本` : "",
        template_id: "",
        template_version: "1.0.0",
        remark: "",
      });
    } else {
      form.setFieldsValue({
        name: template?.name || "",
        template_id: template?.template_id || "",
        template_version: bumpVersion(template?.template_version),
        remark: "",
      });
    }
  }, [open, isNew, template, form]);

  /** 切换保存方式：覆盖时版本号回到当前版本，新版本时重新预填递增后的版本。 */
  function handleSaveModeChange(event) {
    const mode = event.target.value;
    setSaveMode(mode);
    form.setFieldValue(
      "template_version",
      mode === "overwrite"
        ? template?.template_version
        : bumpVersion(template?.template_version)
    );
  }

  return (
    <Modal
      title="保存工作流"
      open={open}
      onCancel={onCancel}
      okText="保存"
      confirmLoading={saving}
      onOk={async () => {
        const values = await form.validateFields();
        onOk({ ...values, overwrite: overwriting });
      }}
      destroyOnClose
    >
      <Form form={form} layout="vertical" style={{ marginTop: 16 }}>
        <Form.Item name="name" label="名称" rules={[{ required: true, message: "请输入名称" }]}>
          <Input
            onChange={(event) => {
              if (isNew && !idTouched) {
                form.setFieldValue("template_id", slugify(event.target.value));
              }
            }}
          />
        </Form.Item>
        <Form.Item
          name="template_id"
          label="模板 ID"
          extra={idExtra || "中文、字母、数字、-、_，2 到 64 个字符"}
          rules={[
            { required: true, message: "请输入模板 ID" },
            { pattern: TEMPLATE_ID_PATTERN, message: "只允许中文、字母、数字、-、_" },
            {
              validator: (_, value) =>
                value === "new"
                  ? Promise.reject(new Error("模板 ID 不能用保留字 new"))
                  : Promise.resolve(),
            },
          ]}
        >
          <Input disabled={!isNew} onChange={() => setIdTouched(true)} />
        </Form.Item>
        {canOverwrite ? (
          <Form.Item
            label="保存方式"
            extra={
              overwriting ? <Text type="warning">{OVERWRITE_HINT}</Text> : undefined
            }
          >
            <Radio.Group
              optionType="button"
              buttonStyle="solid"
              value={saveMode}
              onChange={handleSaveModeChange}
              options={[
                { value: "new", label: "保存为新版本" },
                { value: "overwrite", label: `覆盖当前版本 ${template.template_version}` },
              ]}
            />
          </Form.Item>
        ) : null}
        <Form.Item
          name="template_version"
          label="版本"
          hidden={overwriting}
          extra={
            versionExtra ||
            (isNew ? "首次保存默认 1.0.0" : "每次保存生成新版本，旧版本不会被覆盖")
          }
          rules={[
            { required: true, message: "请输入版本" },
            { pattern: TEMPLATE_VERSION_PATTERN, message: "只允许字母、数字、.、-、_，且不能是 . 或 .." },
          ]}
        >
          <Input />
        </Form.Item>
        <Form.Item name="remark" label="备注">
          <Input.TextArea rows={2} />
        </Form.Item>
      </Form>
    </Modal>
  );
}

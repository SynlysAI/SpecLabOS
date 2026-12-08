import React, { useEffect } from "react";
import { Form, Input, InputNumber, Modal, Switch } from "antd";
import { DEFAULT_INCREMENT_RULE } from "./nodeLibrary";

/**
 * 递增规则配置弹窗，字段与站端工作流页一致。
 *
 * Args:
 *     props.open: 是否显示。
 *     props.initialValue: 规则初始值。
 *     props.onCancel: 取消回调。
 *     props.onOk: 确认回调，参数为规则对象。
 *
 * Returns:
 *     弹窗元素。
 */
export default function IncrementRuleDialog({ open, initialValue, onCancel, onOk }) {
  const [form] = Form.useForm();

  useEffect(() => {
    if (open) {
      form.setFieldsValue({ ...DEFAULT_INCREMENT_RULE, ...(initialValue || {}) });
    }
  }, [open, initialValue, form]);

  /**
   * 校验并提交规则。
   */
  async function handleOk() {
    const values = await form.validateFields();
    onOk(values);
  }

  return (
    <Modal
      title="递增规则"
      open={open}
      onOk={handleOk}
      onCancel={onCancel}
      destroyOnClose
      width={520}
    >
      <Form form={form} layout="vertical" style={{ marginTop: 16 }}>
        <Form.Item
          name="sequence_key"
          label="变量名"
          rules={[{ required: true, message: "请输入变量名" }]}
        >
          <Input placeholder="例如 sample_no" />
        </Form.Item>
        <Form.Item
          name="pattern"
          label="模板"
          extra="可用占位符：{device_id}、{author}、{date}、{counter:03d}"
          rules={[{ required: true, message: "请输入模板" }]}
        >
          <Input placeholder="{device_id}-{author}-{date}-{counter:03d}" />
        </Form.Item>
        <Form.Item
          name="date_format"
          label="日期格式"
          rules={[{ required: true, message: "请输入日期格式" }]}
        >
          <Input placeholder="%Y%m%d" />
        </Form.Item>
        <Form.Item
          name="start"
          label="起始值"
          rules={[{ required: true, message: "请输入起始值" }]}
        >
          <InputNumber min={0} precision={0} style={{ width: "100%" }} />
        </Form.Item>
        <Form.Item
          name="width"
          label="计数位数"
          rules={[{ required: true, message: "请输入计数位数" }]}
        >
          <InputNumber min={1} max={10} precision={0} style={{ width: "100%" }} />
        </Form.Item>
        <Form.Item name="min_value" label="最小值">
          <InputNumber style={{ width: "100%" }} />
        </Form.Item>
        <Form.Item
          name="max_value"
          label="最大值"
          extra="开启循环时必填；不小于最小值（未填时取起始值）"
          dependencies={["min_value", "start", "cycle"]}
          rules={[
            ({ getFieldValue }) => ({
              validator(_, value) {
                if (value === undefined || value === null) {
                  return getFieldValue("cycle")
                    ? Promise.reject(new Error("开启循环时必须填写最大值"))
                    : Promise.resolve();
                }
                const lower =
                  getFieldValue("min_value") ?? getFieldValue("start") ?? 1;
                return value >= lower
                  ? Promise.resolve()
                  : Promise.reject(
                      new Error("最大值不能小于最小值（未填时取起始值）")
                    );
              },
            }),
          ]}
        >
          <InputNumber style={{ width: "100%" }} />
        </Form.Item>
        <Form.Item
          name="cycle"
          label="循环"
          valuePropName="checked"
          dependencies={["max_value"]}
          rules={[
            ({ getFieldValue }) => ({
              validator(_, value) {
                const max = getFieldValue("max_value");
                if (value && (max === undefined || max === null)) {
                  return Promise.reject(new Error("开启循环时必须填写最大值"));
                }
                return Promise.resolve();
              },
            }),
          ]}
        >
          <Switch />
        </Form.Item>
      </Form>
    </Modal>
  );
}

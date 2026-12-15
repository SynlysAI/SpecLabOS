import React, { useEffect, useRef, useState } from "react";
import { Button, Empty, List, Modal, Space, Typography } from "antd";

import StatusTag from "./StatusTag";

const { Paragraph, Text } = Typography;


/**
 * 将步骤结果格式化为可读 JSON 文本。
 *
 * Args:
 *     value: 步骤执行结果。
 *
 * Returns:
 *     格式化后的展示文本。
 */
function formatStepResult(value) {
  if (value === undefined || value === null) {
    return "暂无响应数据";
  }
  if (typeof value === "string") {
    return value;
  }
  try {
    return JSON.stringify(value, null, 2);
  } catch (error) {
    return String(value);
  }
}

/**
 * 运行步骤时间线组件。
 *
 * Args:
 *     steps: 运行步骤列表。
 *     activeIndex: 当前选中高亮的步骤下标，变化时自动滚动到可视区域。
 *
 * Returns:
 *     展示步骤执行顺序、状态与时间信息。
 */
export default function RunStepTimeline({ steps, activeIndex = null }) {
  const [selectedStep, setSelectedStep] = useState(null);
  const [modalType, setModalType] = useState("result");
  const itemRefs = useRef(new Map());

  /** 选中的步骤变化时，把对应行平滑滚动到可视区域。 */
  useEffect(() => {
    if (activeIndex === null || activeIndex === undefined) {
      return;
    }
    itemRefs.current.get(activeIndex)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [activeIndex]);

  if (!steps?.length) {
    return <Empty description="暂无步骤执行记录" />;
  }

  return (
    <>
      <List
        dataSource={steps}
        renderItem={(step, index) => (
          <List.Item>
            <div
              ref={(element) => {
                if (element) {
                  itemRefs.current.set(index, element);
                } else {
                  itemRefs.current.delete(index);
                }
              }}
              style={{
                width: "100%",
                padding: "4px 8px",
                margin: "0 -8px",
                borderRadius: 10,
                transition: "background 0.2s, box-shadow 0.2s",
                background: activeIndex === index ? "#eef4ff" : "transparent",
                boxShadow: activeIndex === index ? "inset 0 0 0 1px #c9daff" : "none",
              }}
            >
              <Space direction="vertical" size={4} style={{ width: "100%" }}>
                <Space style={{ justifyContent: "space-between", width: "100%" }} wrap>
                  <Space>
                    <Text strong>{`${index + 1}. ${step.name}`}</Text>
                    <StatusTag status={step.status} />
                  </Space>
                  <Space>
                    <Text type="secondary">
                      {step.finished_at || step.started_at || "等待执行"}
                    </Text>
                    <Button
                      type="link"
                      size="small"
                      onClick={() => {
                        setModalType("params");
                        setSelectedStep({ ...step, index: index + 1 });
                      }}
                    >
                      查看参数
                    </Button>
                    <Button
                      type="link"
                      size="small"
                      onClick={() => {
                        setModalType("result");
                        setSelectedStep({ ...step, index: index + 1 });
                      }}
                    >
                      查看响应
                    </Button>
                  </Space>
                </Space>
                <Paragraph type="secondary" style={{ marginBottom: 0 }}>
                  {step.description || "未提供步骤说明"}
                </Paragraph>
              </Space>
            </div>
          </List.Item>
        )}
      />
      <Modal
        title={
          selectedStep
            ? `步骤 ${selectedStep.index}: ${selectedStep.name}${modalType === "params" ? " 输入参数" : " 响应结果"}`
            : modalType === "params"
              ? "步骤输入参数"
              : "步骤响应结果"
        }
        open={Boolean(selectedStep)}
        footer={null}
        onCancel={() => {
          setSelectedStep(null);
          setModalType("result");
        }}
        width={720}
      >
        <pre
          style={{
            margin: 0,
            padding: 16,
            borderRadius: 12,
            background: "#f7f8fc",
            overflowX: "auto",
            whiteSpace: "pre-wrap",
            wordBreak: "break-word",
            fontSize: 13,
            lineHeight: 1.6,
          }}
        >
          {formatStepResult(modalType === "params" ? selectedStep?.params : selectedStep?.result)}
        </pre>
      </Modal>
    </>
  );
}

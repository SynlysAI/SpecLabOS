import React, { useEffect, useMemo, useRef, useState } from "react";
import { Alert, Button, Drawer, Input, Space, Tag, message } from "antd";
import { CheckCircleFilled, RobotOutlined, SendOutlined, WarningOutlined } from "@ant-design/icons";
import { KIND_COLORS } from "../deviceCanvas/deviceCanvasNodes";
import { MS_COLORS } from "../multiStation/msCanvasNodes";
import { canvasAgentErrorText, composeCanvasAgent } from "../../services/canvasAgentApi";
import "./agent-compose.css";

/** 各画布的示例描述，空对话时点一下即可填入输入框。 */
const EXAMPLES = {
  device: [
    "先下发氢谱任务，等 30 秒，再查询任务状态",
    "启动设备，等待 1 分钟后停止",
  ],
  multi_station: [
    "从仓库取原料，送到核磁做检测，再用 AGV 送到拉曼，最后人工确认",
    "PI 合成完成后 AGV 转运到核磁，等待 5 分钟",
  ],
  smartaccess: [
    "点击开始按钮，在样品编号框输入 A-001 后回车",
    "点开始，等 3 秒，OCR 识别结果区是否包含 成功",
  ],
};

/** 步骤类型的中文名与强调色。 */
const STEP_LABELS = {
  capability: { label: "能力", color: KIND_COLORS.legacy },
  wait: { label: "等待", color: KIND_COLORS.wait },
  station: { label: "工站", color: MS_COLORS.station },
  agv: { label: "AGV", color: MS_COLORS.agv },
  warehouse: { label: "仓库", color: MS_COLORS.warehouse },
  confirm: { label: "确认", color: MS_COLORS.confirm },
  click: { label: "单击", color: KIND_COLORS.task },
  double_click: { label: "双击", color: KIND_COLORS.task },
  right_click: { label: "右键单击", color: KIND_COLORS.task },
  type: { label: "输入", color: KIND_COLORS.control },
  hotkey: { label: "快捷键", color: KIND_COLORS.task },
  press_enter: { label: "回车", color: KIND_COLORS.task },
  ocr: { label: "OCR", color: KIND_COLORS.query },
};

/** 动作类型的说明文案，随画布类型变化。 */
const SCOPE_HINTS = {
  device: "按设备能力目录编排这台设备的单设备流程",
  multi_station: "按工站群里的工站编排多工站调度流程，AGV 转运默认接在前后两个工站之间",
  smartaccess: "按设备锚点编排桌面自动化步骤",
};

let messageCounter = 0;

/**
 * 生成一条不重复的对话消息 ID。
 *
 * Returns:
 *     消息 ID。
 */
function nextMessageId() {
  messageCounter += 1;
  return `m-${Date.now().toString(36)}-${messageCounter}`;
}

/**
 * 画布 Agent 编排抽屉：多轮对话式地按自然语言生成、修改画布，结果一键应用到画布。
 *
 * Args:
 *     props.open: 是否展开。
 *     props.onClose: 关闭抽屉的回调。
 *     props.canvasType: 画布类型，device / multi_station / smartaccess。
 *     props.context: 传给后端的画布上下文（能力目录、工站群、锚点等）。
 *     props.currentGraph: 当前画布 JSON，供多轮增量修改参考。
 *     props.sessionKey: 会话标识，变化时清空对话（如切换了设备或进入子图）。
 *     props.scopeLabel: 抽屉标题里显示的编排对象，如设备名。
 *     props.applyDisabled: 为 true 时只生成不落画布（如演练进行中）。
 *     props.onApply: 把生成的画布 JSON 应用到画布的回调。
 *
 * Returns:
 *     右侧抽屉。
 */
export default function AgentComposeDrawer({
  open,
  onClose,
  canvasType,
  context,
  currentGraph,
  sessionKey,
  scopeLabel,
  applyDisabled = false,
  onApply,
}) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const listRef = useRef(null);
  // 发送时读最新的画布与回调，避免拿到旧闭包
  const currentGraphRef = useRef(currentGraph);
  currentGraphRef.current = currentGraph;
  const onApplyRef = useRef(onApply);
  onApplyRef.current = onApply;
  const requestSeqRef = useRef(0);

  // 切换编排对象时清空对话，避免把别的设备的步骤带进来
  useEffect(() => {
    requestSeqRef.current += 1;
    setMessages([]);
    setLoading(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionKey, canvasType]);

  // 有新内容时滚到底部
  useEffect(() => {
    const box = listRef.current;
    if (box && open) {
      box.scrollTop = box.scrollHeight;
    }
  }, [messages, loading, open]);

  const examples = useMemo(() => EXAMPLES[canvasType] || [], [canvasType]);
  const hint = SCOPE_HINTS[canvasType] || "";

  /**
   * 把一条生成的画布应用到画布上，并标记这条消息为已应用。
   *
   * Args:
   *     messageId: 对话消息 ID。
   *     graph: 生成的画布 JSON。
   */
  function applyMessage(messageId, graph) {
    if (!graph || applyDisabled) {
      return;
    }
    onApplyRef.current?.(graph);
    setMessages((prev) => prev.map((item) => ({ ...item, applied: item.id === messageId })));
  }

  /** 发送一条描述，等后端返回生成结果。 */
  async function handleSend() {
    const text = input.trim();
    if (!text || loading) {
      return;
    }
    const userMessage = { id: nextMessageId(), role: "user", content: text };
    // 报错的轮次不进历史，免得大模型把错误文本当成对话内容
    const history = messages
      .filter((item) => !item.error)
      .map((item) => ({ role: item.role, content: item.content }));
    setMessages((prev) => [...prev, userMessage]);
    setInput("");
    await submit(text, history);
  }

  /** 把最后一轮失败的请求重发一次：去掉报错消息，沿用最后一条用户描述。 */
  function handleRetry() {
    if (loading) {
      return;
    }
    let lastUserIndex = -1;
    messages.forEach((item, index) => {
      if (item.role === "user") {
        lastUserIndex = index;
      }
    });
    if (lastUserIndex < 0) {
      return;
    }
    const text = messages[lastUserIndex].content;
    const history = messages
      .slice(0, lastUserIndex)
      .filter((item) => !item.error)
      .map((item) => ({ role: item.role, content: item.content }));
    setMessages((prev) => prev.slice(0, lastUserIndex + 1));
    submit(text, history);
  }

  /**
   * 调后端生成并把结果追加到对话里；有画布时直接应用到画布。
   *
   * Args:
   *     text: 本轮用户描述。
   *     history: 本轮之前的对话历史。
   */
  async function submit(text, history) {
    setLoading(true);
    const seq = ++requestSeqRef.current;
    try {
      const result = await composeCanvasAgent({
        canvas_type: canvasType,
        messages: [...history, { role: "user", content: text }],
        current_graph: currentGraphRef.current || null,
        context: context || {},
      });
      if (seq !== requestSeqRef.current) {
        return;
      }
      const assistantMessage = {
        id: nextMessageId(),
        role: "assistant",
        content: result.reply || "已生成",
        steps: result.steps_summary || [],
        warnings: result.warnings || [],
        graph: result.graph || null,
        applied: false,
      };
      setMessages((prev) => [...prev, assistantMessage]);
      if (assistantMessage.graph) {
        if (applyDisabled) {
          message.info("当前状态不能改动画布，生成结果已保留在对话里");
        } else {
          applyMessage(assistantMessage.id, assistantMessage.graph);
          message.success("已按描述生成工作流并应用到画布");
        }
      }
    } catch (error) {
      if (seq !== requestSeqRef.current) {
        return;
      }
      setMessages((prev) => [
        ...prev,
        {
          id: nextMessageId(),
          role: "assistant",
          error: true,
          content: canvasAgentErrorText(error, "生成失败，请稍后重试"),
        },
      ]);
    } finally {
      if (seq === requestSeqRef.current) {
        setLoading(false);
      }
    }
  }

  /**
   * 回车发送，Shift+回车换行。
   *
   * Args:
   *     event: 键盘事件。
   */
  function handlePressEnter(event) {
    if (event.shiftKey) {
      return;
    }
    event.preventDefault();
    handleSend();
  }

  const showEmpty = messages.length === 0 && !loading;

  return (
    <Drawer
      className="ca-drawer"
      title={
        <span className="ca-drawer__title">
          <RobotOutlined />
          Agent 编排
          {scopeLabel ? <span className="ca-drawer__scope">{scopeLabel}</span> : null}
        </span>
      }
      placement="right"
      width={440}
      open={open}
      onClose={onClose}
      mask={false}
      destroyOnClose={false}
    >
      <div className="ca-drawer__body">
        <div className="ca-drawer__list" ref={listRef}>
          {showEmpty ? (
            <div className="ca-empty">
              <div className="ca-empty__hint">{hint}</div>
              <div className="ca-empty__label">试着这样描述：</div>
              {examples.map((example) => (
                <button
                  key={example}
                  type="button"
                  className="ca-empty__example"
                  onClick={() => setInput(example)}
                >
                  {example}
                </button>
              ))}
              <div className="ca-empty__tip">生成后会直接铺到画布上；之后可以继续说「把等待改成 60 秒」来调整。</div>
            </div>
          ) : null}
          {messages.map((item) => (
            <div key={item.id} className={`ca-msg ca-msg--${item.role}${item.error ? " is-error" : ""}`}>
              <div className="ca-msg__role">{item.role === "user" ? "你" : "AI"}</div>
              <div className="ca-msg__content">
                <div className="ca-msg__text">{item.content}</div>
                {item.steps?.length ? (
                  <ol className="ca-steps">
                    {item.steps.map((step, index) => {
                      const meta = STEP_LABELS[step.type] || { label: step.type, color: "#667085" };
                      return (
                        <li key={step.id || index} className="ca-steps__item">
                          <span className="ca-steps__index">{index + 1}</span>
                          <Tag className="ca-steps__tag" color={meta.color}>
                            {meta.label}
                          </Tag>
                          <span className="ca-steps__title">{step.title}</span>
                          {step.detail ? <span className="ca-steps__detail">{step.detail}</span> : null}
                        </li>
                      );
                    })}
                  </ol>
                ) : null}
                {item.warnings?.length ? (
                  <div className="ca-warn">
                    <WarningOutlined />
                    <ul>
                      {item.warnings.map((warning, index) => (
                        <li key={index}>{warning}</li>
                      ))}
                    </ul>
                  </div>
                ) : null}
                {item.graph ? (
                  <div className="ca-msg__actions">
                    {item.applied ? (
                      <>
                        <span className="ca-msg__applied">
                          <CheckCircleFilled />
                          已应用到画布
                        </span>
                        <Button
                          type="link"
                          size="small"
                          disabled={applyDisabled}
                          onClick={() => applyMessage(item.id, item.graph)}
                        >
                          重新应用
                        </Button>
                      </>
                    ) : (
                      <Button
                        type="primary"
                        size="small"
                        disabled={applyDisabled}
                        onClick={() => applyMessage(item.id, item.graph)}
                      >
                        应用到画布
                      </Button>
                    )}
                  </div>
                ) : null}
                {item.error ? (
                  <Button type="link" size="small" onClick={handleRetry} disabled={loading}>
                    重试
                  </Button>
                ) : null}
              </div>
            </div>
          ))}
          {loading ? (
            <div className="ca-msg ca-msg--assistant">
              <div className="ca-msg__role">AI</div>
              <div className="ca-msg__content">
                <span className="ca-typing">
                  正在理解描述并生成工作流
                  <i />
                  <i />
                  <i />
                </span>
              </div>
            </div>
          ) : null}
        </div>
        {applyDisabled ? (
          <Alert className="ca-drawer__alert" type="info" showIcon message="当前状态只生成不改画布，结束后再点「应用到画布」" />
        ) : null}
        <div className="ca-drawer__composer">
          <Input.TextArea
            className="ca-drawer__input"
            value={input}
            autoSize={{ minRows: 2, maxRows: 6 }}
            placeholder="描述你要的流程，例如：核磁测完用 AGV 送到拉曼再测一次"
            onChange={(event) => setInput(event.target.value)}
            onPressEnter={handlePressEnter}
          />
          <Space className="ca-drawer__composer-actions">
            <span className="ca-drawer__enter-tip">Enter 发送 · Shift+Enter 换行</span>
            <Button
              type="primary"
              icon={<SendOutlined />}
              loading={loading}
              disabled={!input.trim()}
              onClick={handleSend}
            >
              发送
            </Button>
          </Space>
        </div>
      </div>
    </Drawer>
  );
}

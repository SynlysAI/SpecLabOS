import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Empty } from "antd";
import { createPortal } from "react-dom";
import "./run-pipeline.css";

/** 步骤状态到管线节点状态的映射，未列出的状态一律按等待处理。 */
const NODE_STATE_MAP = {
  success: "done",
  running: "run",
  waiting_device: "wait_device",
  failed: "failed",
  cancelled: "cancelled",
};

/** 节点状态的中文名称。 */
const STATE_LABELS = {
  done: "已完成",
  run: "运行中",
  wait_device: "等待设备",
  failed: "失败",
  cancelled: "已取消",
  wait: "等待",
};

/** 悬浮卡片里状态标签的配色。 */
const TAG_STYLES = {
  done: { background: "rgba(24,180,122,.18)", color: "#3bd69b" },
  run: { background: "rgba(62,139,255,.2)", color: "#7eb2ff" },
  wait: { background: "rgba(255,255,255,.08)", color: "#98a2b3" },
  wait_device: { background: "rgba(232,147,12,.2)", color: "#ffb302" },
  failed: { background: "rgba(255,77,79,.2)", color: "#ff7875" },
  cancelled: { background: "rgba(255,255,255,.08)", color: "#98a2b3" },
};

/** 图例固定展示的状态。 */
const LEGEND_BASE = ["done", "run", "wait", "failed"];
/** 图例只在出现时才展示的状态。 */
const LEGEND_OPTIONAL = ["wait_device", "cancelled"];

/** 处于推进中的节点状态，此时按秒刷新计时。 */
const ACTIVE_STATES = new Set(["run", "wait_device"]);

const SVG_HEIGHT = 150;
const CENTER_Y = 62;
const SIDE_PAD = 48;
const SPACING_MAX = 176;
const SPACING_MIN = 108;
const RADIUS_MIN = 19;
const RADIUS_MAX = 32;
const TICK_MS = 1000;
const TIP_WIDTH = 280;
const TIP_HEIGHT = 170;
const TIP_GAP = 16;

/**
 * 解析后端返回的本地时间文本为时间戳。
 *
 * Args:
 *     text: 形如 "2026-12-15 10:30:45" 的时间文本。
 *
 * Returns:
 *     时间戳；无法解析时为 null。
 */
function parseLocalTime(text) {
  if (!text) {
    return null;
  }
  const normalized = /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}(:\d{2})?$/.test(text)
    ? text.replace(" ", "T")
    : text;
  const value = new Date(normalized);
  return Number.isNaN(value.getTime()) ? null : value.getTime();
}

/**
 * 将毫秒时长格式化为计时文本。
 *
 * Args:
 *     ms: 毫秒数。
 *
 * Returns:
 *     "mm:ss" 或 "h:mm:ss" 文本。
 */
function formatElapsed(ms) {
  const total = Math.max(0, Math.floor(ms / 1000));
  const hours = Math.floor(total / 3600);
  const minutes = String(Math.floor((total % 3600) / 60)).padStart(2, "0");
  const seconds = String(total % 60).padStart(2, "0");
  return hours > 0 ? `${hours}:${minutes}:${seconds}` : `${minutes}:${seconds}`;
}

/**
 * 按节点间距截断步骤名称，避免相邻标签重叠。
 *
 * Args:
 *     name: 步骤名称。
 *     spacing: 相邻节点间距（像素）。
 *
 * Returns:
 *     截断后的名称，完整名称在悬浮卡片里查看。
 */
function truncateName(name, spacing) {
  const maxChars = spacing >= 150 ? 10 : spacing >= 128 ? 8 : 7;
  return name.length > maxChars ? `${name.slice(0, maxChars - 1)}…` : name;
}

/**
 * 提取失败步骤的错误说明。
 *
 * Args:
 *     step: 步骤详情。
 *
 * Returns:
 *     错误文本，没有时为空串。
 */
function resolveError(step) {
  const error = step?.result?.error;
  if (typeof error === "string") {
    return error;
  }
  return error ? JSON.stringify(error) : "";
}

/**
 * 计算悬浮卡片的位置，贴边时翻转到鼠标另一侧。
 *
 * Args:
 *     event: 鼠标事件。
 *
 * Returns:
 *     卡片左上角的 fixed 坐标。
 */
function getTipPosition(event) {
  let x = event.clientX + TIP_GAP;
  let y = event.clientY + TIP_GAP;
  if (x + TIP_WIDTH > window.innerWidth - 8) {
    x = event.clientX - TIP_WIDTH - TIP_GAP;
  }
  if (y + TIP_HEIGHT > window.innerHeight - 8) {
    y = event.clientY - TIP_HEIGHT - TIP_GAP;
  }
  return { x, y };
}

/**
 * 渲染节点中心的状态图形。
 *
 * Args:
 *     node: 管线节点数据。
 *     radius: 节点半径（像素）。
 *     elapsed: 运行中节点的已运行时长文本。
 *
 * Returns:
 *     对应状态的 SVG 图形。
 */
function renderNodeBody(node, radius, elapsed) {
  switch (node.state) {
    case "done":
      return (
        <>
          <circle className="rp-disc rp-disc--done" r={radius} />
          <path
            className="rp-tick"
            d="M-9 1 L-2.5 8 L10 -7"
            strokeWidth={radius < 26 ? 2.6 : 3.2}
          />
        </>
      );
    case "run":
      return (
        <>
          <circle className="rp-pulse" r={radius + 12} />
          <circle className="rp-ring" r={radius + 5} />
          <circle className="rp-disc rp-disc--run" r={radius} />
          {radius >= 24 && elapsed ? (
            <text className="rp-run-text">{elapsed}</text>
          ) : (
            <circle className="rp-core" r={Math.max(4, radius * 0.26)} />
          )}
        </>
      );
    case "wait_device":
      return (
        <>
          <circle className="rp-pulse rp-pulse--warn" r={radius + 10} />
          <circle className="rp-disc rp-disc--wait-device" r={radius} />
          <text className="rp-badge-text">!</text>
        </>
      );
    case "failed":
      return (
        <>
          <circle className="rp-disc rp-disc--failed" r={radius} />
          <path className="rp-cross" d="M-6 -6 L6 6 M6 -6 L-6 6" />
        </>
      );
    case "cancelled":
      return (
        <>
          <circle className="rp-disc rp-disc--cancelled" r={radius} />
          <path className="rp-dash" d="M-7 0 L7 0" />
        </>
      );
    default:
      return (
        <>
          <circle className="rp-disc rp-disc--wait" r={radius} />
          <text className="rp-seq">{node.index + 1}</text>
        </>
      );
  }
}

/**
 * 节点悬浮摘要卡片。
 *
 * Args:
 *     node: 管线节点数据。
 *     elapsed: 运行中节点的已运行时长文本。
 *     position: 卡片左上角的 fixed 坐标。
 *
 * Returns:
 *     深色摘要卡片元素。
 */
function PipelineTip({ node, elapsed, position }) {
  // 还没开始过的节点没有结束时间可言，不展示这一行
  const showTime = node.state !== "wait" && node.state !== "wait_device";
  const timeLabel = node.state === "run" ? "已运行" : "结束";
  const timeValue = node.state === "run" ? elapsed || "-" : node.finishedText || "-";
  return (
    <div className="rp-tip" style={{ left: position.x, top: position.y }}>
      <h5 className="rp-tip__head">
        {node.name}
        <span className="rp-tip__tag" style={TAG_STYLES[node.state]}>
          {STATE_LABELS[node.state]}
        </span>
      </h5>
      {node.description ? <p className="rp-tip__desc">{node.description}</p> : null}
      <hr />
      <div className="rp-tip__row">
        <span>开始</span>
        <em>{node.startedText || "-"}</em>
      </div>
      {showTime ? (
        <div className="rp-tip__row">
          <span>{timeLabel}</span>
          <em>{timeValue}</em>
        </div>
      ) : null}
      {node.error ? (
        <div className="rp-tip__row">
          <span>错误</span>
          <em className="is-danger">{node.error}</em>
        </div>
      ) : null}
      <div className="rp-tip__foot">点击定位到步骤明细</div>
    </div>
  );
}

/**
 * 流程进度管线组件。
 *
 * 以自适应宽度的 SVG 展示各步骤的推进状态：已完成（绿勾）、运行中（旋转环 + 脉冲 + 已运行时长）、
 * 等待（虚线盘 + 序号）、等待设备（橙色感叹号）、失败（红叉）、取消（灰色横线）。
 * 悬浮节点显示摘要卡片，点击节点向外抛出 select 事件用于定位步骤明细。
 *
 * Args:
 *     steps: 运行步骤列表。
 *     activeIndex: 当前选中节点的下标，用于高亮。
 *     onSelect: 节点点击回调，参数为步骤下标。
 *
 * Returns:
 *     管线画布元素。
 */
export default function RunPipeline({ steps, activeIndex = null, onSelect }) {
  const boxRef = useRef(null);
  const [boxWidth, setBoxWidth] = useState(900);
  const [now, setNow] = useState(() => Date.now());
  const [tip, setTip] = useState(null);

  const nodes = useMemo(
    () =>
      (steps || []).map((step, index) => {
        const state = NODE_STATE_MAP[step.status] || "wait";
        return {
          index,
          key: `${index}-${step.name || ""}`,
          name: step.name || `步骤 ${index + 1}`,
          description: step.description || "",
          state,
          startedText: step.started_at || "",
          finishedText: step.finished_at || "",
          startedAt: parseLocalTime(step.started_at),
          error: resolveError(step),
        };
      }),
    [steps],
  );
  const hasNodes = nodes.length > 0;
  const live = useMemo(() => nodes.some((node) => ACTIVE_STATES.has(node.state)), [nodes]);
  const doneCount = nodes.filter((node) => node.state === "done").length;
  const legend = LEGEND_BASE.concat(
    LEGEND_OPTIONAL.filter((state) => nodes.some((node) => node.state === state)),
  );

  /** 监听画布宽度：先压缩间距与半径保证全部可见，压到下限后转横向滚动。 */
  useLayoutEffect(() => {
    const element = boxRef.current;
    if (!element) {
      return undefined;
    }
    const update = () => setBoxWidth(Math.max(320, Math.floor(element.clientWidth)));
    update();
    const observer = new ResizeObserver(update);
    observer.observe(element);
    return () => observer.disconnect();
  }, [hasNodes]);

  /** 有节点在推进时每秒刷新计时，静态任务不空转。 */
  useEffect(() => {
    if (!live) {
      return undefined;
    }
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), TICK_MS);
    return () => clearInterval(timer);
  }, [live]);

  const geometry = useMemo(() => {
    const count = Math.max(nodes.length, 1);
    const available = Math.max(boxWidth - SIDE_PAD * 2, 0);
    const fitSpacing = Math.min(SPACING_MAX, available / Math.max(count - 1, 1));
    const spacing = Math.max(fitSpacing, SPACING_MIN);
    const svgWidth = fitSpacing >= SPACING_MIN ? boxWidth : SIDE_PAD * 2 + spacing * (count - 1);
    const radius = Math.max(RADIUS_MIN, Math.min(RADIUS_MAX, spacing * 0.19));
    const x0 = (svgWidth - spacing * (count - 1)) / 2;
    return { spacing, radius, x0, svgWidth };
  }, [nodes.length, boxWidth]);

  const nodeView = useMemo(
    () => nodes.map((node, index) => ({ ...node, cx: geometry.x0 + index * geometry.spacing })),
    [nodes, geometry],
  );

  /** 连线状态看两端：指向推进中节点时流动，起点已完成时变绿，其余保持等待。 */
  const links = useMemo(() => {
    const { radius } = geometry;
    return nodeView.slice(0, -1).map((node, index) => {
      const next = nodeView[index + 1];
      let kind = "wait";
      if (ACTIVE_STATES.has(next.state)) {
        kind = "run";
      } else if (node.state === "done") {
        kind = "done";
      }
      return {
        key: `${node.key}-link`,
        x1: node.cx + radius + 10,
        x2: next.cx - radius - 10,
        kind,
      };
    });
  }, [nodeView, geometry]);

  /**
   * 计算运行中节点的已运行时长文本。
   *
   * Args:
   *     node: 管线节点数据。
   *
   * Returns:
   *     计时文本；节点不在运行或缺少开始时间时为空串。
   */
  function elapsedText(node) {
    return node.state === "run" && node.startedAt ? formatElapsed(now - node.startedAt) : "";
  }

  /**
   * 显示节点悬浮卡片。
   *
   * Args:
   *     event: 鼠标事件。
   *     node: 管线节点数据。
   */
  function showTip(event, node) {
    setTip({ node, position: getTipPosition(event) });
  }

  /**
   * 鼠标移动时跟随更新卡片位置。
   *
   * Args:
   *     event: 鼠标事件。
   */
  function moveTip(event) {
    setTip((previous) => (previous ? { ...previous, position: getTipPosition(event) } : previous));
  }

  /** 隐藏节点悬浮卡片。 */
  function hideTip() {
    setTip(null);
  }

  if (!hasNodes) {
    return <Empty description="暂无流程节点" image={Empty.PRESENTED_IMAGE_SIMPLE} />;
  }

  return (
    <div className="rp-stage">
      <div className="rp-head">
        <div className="rp-progress">
          {live ? <span className="rp-progress__live" /> : null}
          <span>{`${doneCount} / ${nodes.length} 步`}</span>
        </div>
        <div className="rp-legend">
          {legend.map((state) => (
            <span key={state}>
              <i className={`rp-lg rp-lg--${state}`} />
              {STATE_LABELS[state]}
            </span>
          ))}
        </div>
      </div>
      <div ref={boxRef} className="rp-box">
        <svg width={geometry.svgWidth} height={SVG_HEIGHT}>
          {links.map((link) => (
            <line
              key={link.key}
              className={`rp-pipe--${link.kind}`}
              x1={link.x1}
              y1={CENTER_Y}
              x2={link.x2}
              y2={CENTER_Y}
            />
          ))}
          {nodeView.map((node) => {
            const elapsed = elapsedText(node);
            const stateLabel = elapsed ? `${STATE_LABELS.run} ${elapsed}` : STATE_LABELS[node.state];
            return (
              <g
                key={node.key}
                className="rp-node"
                transform={`translate(${node.cx}, ${CENTER_Y})`}
                onMouseEnter={(event) => showTip(event, node)}
                onMouseMove={moveTip}
                onMouseLeave={hideTip}
                onClick={() => onSelect?.(node.index)}
              >
                <circle className="rp-halo" r={geometry.radius + 14} />
                {node.index === activeIndex ? (
                  <circle className="rp-sel" r={geometry.radius + 9} />
                ) : null}
                {renderNodeBody(node, geometry.radius, elapsed)}
                <text className="rp-step-no" y={-geometry.radius - 16}>
                  {`STEP ${String(node.index + 1).padStart(2, "0")}`}
                </text>
                <text className="rp-name" y={geometry.radius + 26}>
                  {truncateName(node.name, geometry.spacing)}
                </text>
                <text className={`rp-state rp-state--${node.state}`} y={geometry.radius + 44}>
                  {stateLabel}
                </text>
              </g>
            );
          })}
        </svg>
      </div>
      {tip
        ? createPortal(
            <PipelineTip node={tip.node} elapsed={elapsedText(tip.node)} position={tip.position} />,
            document.body,
          )
        : null}
    </div>
  );
}

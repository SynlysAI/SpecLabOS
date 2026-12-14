import React from "react";
import { Button, Dropdown, Tag } from "antd";
import {
  ArrowRightOutlined,
  CheckCircleFilled,
  DownOutlined,
  LoadingOutlined,
} from "@ant-design/icons";
import { useCanvasActions } from "../canvasKit/canvasContext";

/** 右键菜单里的条目。 */
const MENU_KEYS = { enter: "enter", import: "import", clear: "clear" };

/**
 * 设备工站节点卡片：标题行下方显示设备名、子图状态和进入子图的入口。
 *
 * Args:
 *     props.id: 节点 ID。
 *     props.data: 节点数据。
 *     props.disabled: 只读时为 true。
 *     props.runState: 模拟演练时的运行态，取 running、waiting、done。
 *
 * Returns:
 *     卡片徽标元素。
 */
export default function StationNodeBadge({ id, data, disabled, runState }) {
  const actions = useCanvasActions() || {};
  const subgraph = actions.getSubgraph?.(id);
  const stepCount =
    subgraph?.nodes?.filter(
      (node) => node.type === "capability" || node.type === "wait"
    ).length || 0;
  const hasTemplate = Boolean(subgraph?.templateId);
  const issues = (actions.issues || []).filter((issue) => issue.node_id === id);
  const hasDevice = Boolean(data?.deviceKey);

  /**
   * 处理右键菜单点击。
   *
   * Args:
   *     key: 被点条目的键。
   */
  function handleMenu(key) {
    if (key === MENU_KEYS.enter) {
      actions.enterSubgraph?.(id);
    } else if (key === MENU_KEYS.import) {
      actions.importTemplateIntoSubgraph?.(id);
    } else if (key === MENU_KEYS.clear) {
      actions.clearSubgraph?.(id);
    }
  }

  return (
    <div className="ms-station-badge">
      <div className="ms-station-badge__row">
        <Tag color={data?.deviceKind === "smartaccess" ? "blue" : "geekblue"}>
          {data?.deviceKind === "smartaccess" ? "SmartAccess" : "API 接入"}
        </Tag>
        <span
          className={`ms-station-badge__state ms-station-badge__state--${runState || "idle"}`}
        >
          {runState === "running" ? (
            <>
              <LoadingOutlined /> 执行中
            </>
          ) : runState === "waiting" ? (
            "等待中"
          ) : runState === "done" ? (
            <>
              <CheckCircleFilled /> 已完成
            </>
          ) : hasTemplate ? (
            "已配置子流程"
          ) : stepCount > 0 ? (
            `子流程 ${stepCount} 步`
          ) : (
            "未配置子流程"
          )}
        </span>
      </div>
      {!hasDevice ? (
        <div className="ms-station-badge__hint">请展开节点选择这台工站对应的设备</div>
      ) : null}
      {issues.length ? <div className="ms-station-badge__hint">{issues[0].message}</div> : null}
      <div className="ms-station-badge__actions">
        <Dropdown
          menu={{
            items: [
              { key: MENU_KEYS.enter, icon: <ArrowRightOutlined />, label: "进入子图编辑" },
              { key: MENU_KEYS.import, label: "导入该设备的单设备模板" },
              {
                key: MENU_KEYS.clear,
                danger: true,
                disabled: !stepCount && !hasTemplate,
                label: "清空子流程",
              },
            ],
            onClick: ({ key }) => handleMenu(key),
          }}
          trigger={["click"]}
          disabled={disabled}
        >
          <Button size="small" type="link" icon={<DownOutlined />} disabled={disabled}>
            更多
          </Button>
        </Dropdown>
        <Button
          size="small"
          type="primary"
          ghost
          icon={<ArrowRightOutlined />}
          disabled={disabled || !hasDevice}
          onClick={() => actions.enterSubgraph?.(id)}
        >
          进入子图
        </Button>
      </div>
    </div>
  );
}

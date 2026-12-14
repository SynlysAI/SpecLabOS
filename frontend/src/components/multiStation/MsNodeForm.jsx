import React from "react";
import { Button, Input, InputNumber, Select, Switch, Tag } from "antd";
import { RocketOutlined, StopOutlined } from "@ant-design/icons";
import { useCanvasActions } from "../canvasKit/canvasContext";
import { Field, JsonField } from "../deviceCanvas/SchemaFields";
import {
  AGV_STATUS_LABELS,
  AGV_TERMINAL_STATUSES,
} from "../../services/agvApi";
import {
  AGV_ACTIONS,
  AGV_OWNERS,
  MAX_WAIT_SECONDS,
  TIMEOUT_POLICIES,
  WAIT_SECONDS_DEFAULT,
  WAREHOUSE_DEFAULT_NAME,
  isTransferPointType,
} from "./msCanvasNodes";
import { effectiveAgvEndpoints, resolveAgvForNode } from "./msCanvasModel";

const FULL_WIDTH = { width: "100%" };
const MAX_STEP_TIMEOUT_SECONDS = 604800;
// 转运动作里回待命点需要空车移动接口，调度系统目前不支持，选项保留但不可选
const AGV_ACTION_OPTIONS = AGV_ACTIONS.map((item) =>
  item.value === "return_home"
    ? { ...item, disabled: true, label: `${item.label}（调度系统暂不支持）` }
    : item
);

/**
 * 取转运状态对应的标签颜色。
 *
 * Args:
 *     status: 转运状态。
 *
 * Returns:
 *     antd 标签颜色名。
 */
function statusTone(status) {
  if (status === "SUCCEEDED") {
    return "success";
  }
  if (status === "FAILED" || status === "CANCELED") {
    return "error";
  }
  if (status === "CANCELING") {
    return "warning";
  }
  return "processing";
}

/**
 * 把接口返回的时间格式化成时分秒。
 *
 * Args:
 *     value: ISO 时间字符串。
 *
 * Returns:
 *     时分秒文本；没有时间时为空串。
 */
function formatClock(value) {
  if (!value) {
    return "";
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  return date.toLocaleTimeString("zh-CN", { hour12: false });
}

/**
 * 父图节点的配置表单：设备工站、AGV 转运、仓库、等待、人工确认。
 *
 * Args:
 *     props.id: 节点 ID。
 *     props.type: 节点类型。
 *     props.data: 节点数据。
 *     props.disabled: 只读时为 true。
 *     props.onChange: 字段变化回调，参数是增量补丁。
 *
 * Returns:
 *     表单元素。
 */
export default function MsNodeForm({ id, type, data, disabled = false, onChange }) {
  const actions = useCanvasActions() || {};
  const devices = actions.msDevices || [];
  const group = actions.msGroup || null;
  const safe = data || {};
  const ordered = actions.getOrderedNodes ? actions.getOrderedNodes() : [];
  // AGV 转运的起点、终点可以选设备工站或仓库
  const transferOptions = ordered
    .filter((node) => isTransferPointType(node.type))
    .map((node) => ({
      value: node.id,
      label: `${node.data?.displayName || node.id}${node.type === "warehouse" ? "（仓库）" : ""}${
        node.id === id ? "（本节点）" : ""
      }`,
    }));

  /**
   * 更新一个节点字段。
   *
   * Args:
   *     field: 字段名。
   *     value: 新值。
   */
  function set(field, value) {
    onChange({ [field]: value });
  }

  if (type === "station") {
    const selected = devices.find((device) => device.key === safe.deviceKey);
    return (
      <div className="sa-canvas-form">
        <Field label="设备工站" required stacked>
          <Select
            size="small"
            disabled={disabled}
            style={FULL_WIDTH}
            showSearch
            optionFilterProp="label"
            value={safe.deviceKey || undefined}
            placeholder={group ? "选择工站群里的设备" : "选择这台工站对应的设备"}
            options={devices.map((device) => ({
              value: device.key,
              label: `${device.name || device.key}（${device.kind === "smartaccess" ? "SmartAccess" : "API"}）`,
            }))}
            onChange={(value) => {
              const device = devices.find((item) => item.key === value) || {};
              onChange({
                deviceKey: value,
                deviceKind: device.kind || "api",
                deviceName: device.name || value,
                stationName: device.stationName || "",
                displayName: safe.displayName || device.name || value,
              });
            }}
          />
        </Field>
        <Field label="工站名称">
          <Input
            size="small"
            disabled={disabled}
            value={safe.displayName ?? ""}
            onChange={(event) => set("displayName", event.target.value)}
          />
        </Field>
        {selected ? (
          <div className="dc-hint">
            {group
              ? `调度系统工站名：${selected.stationName || selected.name || selected.key}`
              : `${selected.category || "设备"} · ${selected.location || "未设置位置"}`}
            {selected.enabled === false ? " · 设备未启用" : ""}
            {selected.exists === false ? " · 平台里没有这台设备" : ""}
          </div>
        ) : null}
        <div className="dc-group-title">子流程</div>
        <Field label="执行方式">
          <Select
            size="small"
            disabled={disabled}
            style={FULL_WIDTH}
            value={safe.subflowMode || "subgraph"}
            options={[
              { value: "subgraph", label: "在本节点子图中编排" },
              { value: "template", label: "引用该设备的单设备模板" },
            ]}
            onChange={(value) => set("subflowMode", value)}
          />
        </Field>
        <Field label="子流程异常时">
          <Select
            size="small"
            disabled={disabled}
            style={FULL_WIDTH}
            value={safe.onTimeout || "fail"}
            options={TIMEOUT_POLICIES}
            onChange={(value) => set("onTimeout", value)}
          />
        </Field>
        <Field label="最长执行（秒）">
          <InputNumber
            size="small"
            disabled={disabled}
            min={1}
            max={MAX_STEP_TIMEOUT_SECONDS}
            value={safe.timeoutSeconds ?? 3600}
            onChange={(value) => set("timeoutSeconds", value ?? undefined)}
            style={FULL_WIDTH}
          />
        </Field>
        <Field label="步骤说明" stacked>
          <Input.TextArea
            size="small"
            autoSize={{ minRows: 2, maxRows: 6 }}
            disabled={disabled}
            value={safe.description ?? ""}
            placeholder="记录这一步的目的或注意事项"
            onChange={(event) => set("description", event.target.value)}
          />
        </Field>
      </div>
    );
  }

  if (type === "warehouse") {
    return (
      <div className="sa-canvas-form">
        <Field label="仓库名称" required>
          <Input
            size="small"
            disabled={disabled}
            value={safe.displayName ?? WAREHOUSE_DEFAULT_NAME}
            onChange={(event) => set("displayName", event.target.value)}
          />
        </Field>
        <Field label="说明" stacked>
          <Input.TextArea
            size="small"
            autoSize={{ minRows: 2, maxRows: 5 }}
            disabled={disabled}
            value={safe.description ?? ""}
            placeholder="例如：原料仓、成品仓、暂存区"
            onChange={(event) => set("description", event.target.value)}
          />
        </Field>
        <div className="dc-hint">
          放在 AGV 转运节点前面，表示小车来仓库取物料；放在后面，表示小车把物料送到仓库。
          仓库的出入库接口后续对接，现在只作为转运的起点或终点。
        </div>
      </div>
    );
  }

  if (type === "agv") {
    // 生效的起终点、执行的小车，以及这一步真实下发后的转运进度
    const endpoints = effectiveAgvEndpoints({ id, data: safe }, ordered);
    const agvResolution = resolveAgvForNode(
      group,
      safe,
      endpoints,
      new Map(ordered.map((node) => [node.id, node]))
    );
    // 起点或终点是仓库时暂不能真实下发：仓库的出入库接口还没对接
    const warehouseInvolved =
      agvResolution.source?.type === "warehouse" || agvResolution.target?.type === "warehouse";
    const live = actions.msLive && actions.msLive.nodeId === id ? actions.msLive : null;
    const liveTerminal = Boolean(live && AGV_TERMINAL_STATUSES.includes(live.status));
    const liveRunning = Boolean(live && !liveTerminal);
    return (
      <div className="sa-canvas-form">
        <div className="dc-group-title">转运任务</div>
        <Field label="转运动作" required>
          <Select
            size="small"
            disabled={disabled}
            style={FULL_WIDTH}
            value={safe.agvAction || "deliver"}
            options={AGV_ACTION_OPTIONS}
            onChange={(value) => set("agvAction", value)}
          />
        </Field>
        {safe.agvAction === "return_home" ? null : (
          <>
            <Field label="起点" required>
              <Select
                size="small"
                disabled={disabled}
                style={FULL_WIDTH}
                allowClear
                value={safe.sourceStationId || undefined}
                placeholder="默认取链上相邻的上一个工站或仓库"
                options={transferOptions}
                onChange={(value) => set("sourceStationId", value)}
              />
            </Field>
            <Field label="终点" required>
              <Select
                size="small"
                disabled={disabled}
                style={FULL_WIDTH}
                allowClear
                value={safe.targetStationId || undefined}
                placeholder="默认取链上相邻的下一个工站或仓库"
                options={transferOptions}
                onChange={(value) => set("targetStationId", value)}
              />
            </Field>
          </>
        )}
        <Field label="AGV 归属">
          <Select
            size="small"
            disabled={disabled}
            style={FULL_WIDTH}
            value={safe.owner || "source_station"}
            options={AGV_OWNERS}
            onChange={(value) => set("owner", value)}
          />
        </Field>
        <div className={`ms-live__note${agvResolution.error ? " is-error" : ""}`}>
          {agvResolution.error
            ? agvResolution.error
            : `执行小车：${agvResolution.agv.name || agvResolution.agv.serial}（编号 ${agvResolution.agv.serial}）· 调度系统 ${group.name}`}
        </div>
        <div className="dc-group-title">转运对象</div>
        <Field label="样品编号">
          <Input
            size="small"
            disabled={disabled}
            value={safe.sampleId ?? ""}
            placeholder="可用引用，如 ${step-1.sample_id}"
            onChange={(event) => set("sampleId", event.target.value)}
          />
        </Field>
        <Field label="载具编号">
          <Input
            size="small"
            disabled={disabled}
            value={safe.carrierId ?? ""}
            placeholder="可选，如托盘或样品架编号"
            onChange={(event) => set("carrierId", event.target.value)}
          />
        </Field>
        <div className="dc-group-title">异常处理</div>
        <Field label="超时后">
          <Select
            size="small"
            disabled={disabled}
            style={FULL_WIDTH}
            value={safe.onTimeout || "fail"}
            options={TIMEOUT_POLICIES}
            onChange={(value) => set("onTimeout", value)}
          />
        </Field>
        <Field label="转运超时（秒）">
          <InputNumber
            size="small"
            disabled={disabled}
            min={1}
            max={MAX_STEP_TIMEOUT_SECONDS}
            value={safe.timeoutSeconds ?? 1800}
            onChange={(value) => set("timeoutSeconds", value ?? undefined)}
            style={FULL_WIDTH}
          />
        </Field>
        <Field label="厂商扩展参数" stacked description="对接具体 AGV 厂商时补充的私有参数，调度框架原样透传">
          <JsonField
            value={safe.vendorParams}
            onChange={(value) => set("vendorParams", value)}
            disabled={disabled}
            placeholder="对接 AGV 厂商后按其接口文档填写"
          />
        </Field>
        <Field label="步骤说明" stacked>
          <Input.TextArea
            size="small"
            autoSize={{ minRows: 2, maxRows: 6 }}
            disabled={disabled}
            value={safe.description ?? ""}
            onChange={(event) => set("description", event.target.value)}
          />
        </Field>
        <div className="dc-group-title">联调</div>
        <div className="ms-live">
          <div className="ms-live__actions">
            <Button
              size="small"
              type="primary"
              ghost
              icon={<RocketOutlined />}
              disabled={
                disabled ||
                !group ||
                warehouseInvolved ||
                Boolean(agvResolution.error) ||
                liveRunning
              }
              onClick={() => actions.startLiveTransport?.(id)}
            >
              真实下发这一步
            </Button>
            {live && !liveTerminal ? (
              <Button
                size="small"
                danger
                icon={<StopOutlined />}
                disabled={disabled}
                onClick={() => actions.cancelLiveTransport?.()}
              >
                取消转运
              </Button>
            ) : null}
          </div>
          {!group ? (
            <div className="dc-hint">选择工站群后才能把这一步真实下发给调度系统；现在只能用「模拟演练」。</div>
          ) : warehouseInvolved ? (
            <div className="dc-hint">起点或终点是仓库：仓库的出入库接口还没对接，这一步暂不能真实下发，可先用「模拟演练」。</div>
          ) : null}
          {live ? (
            <div className="ms-live__panel">
              <div className="ms-live__head">
                <Tag color={statusTone(live.status)}>{AGV_STATUS_LABELS[live.status] || live.status}</Tag>
                <span className="ms-live__id">{live.transport_id}</span>
              </div>
              {(live.warnings || []).map((item) => (
                <div key={item} className="ms-live__warning">
                  {item}
                </div>
              ))}
              {live.error && live.status === "FAILED" ? (
                <div className="ms-live__warning">{live.error.message}</div>
              ) : null}
              <div className="ms-live__events">
                {(live.events || [])
                  .slice(-6)
                  .map((event, index) => (
                    <div key={`${event.type}-${index}`} className="ms-live__event">
                      <span className="ms-log__time">{formatClock(event.at)}</span>
                      <span>{event.message}</span>
                    </div>
                  ))}
              </div>
            </div>
          ) : null}
        </div>
      </div>
    );
  }

  if (type === "wait") {
    return (
      <div className="sa-canvas-form">
        <Field label="等待时长（秒）">
          <InputNumber
            size="small"
            disabled={disabled}
            min={1}
            max={MAX_WAIT_SECONDS}
            value={safe.waitSeconds ?? WAIT_SECONDS_DEFAULT}
            onChange={(value) => set("waitSeconds", value ?? undefined)}
            style={FULL_WIDTH}
          />
        </Field>
        <Field label="步骤说明" stacked>
          <Input.TextArea
            size="small"
            autoSize={{ minRows: 2, maxRows: 6 }}
            disabled={disabled}
            value={safe.description ?? ""}
            onChange={(event) => set("description", event.target.value)}
          />
        </Field>
      </div>
    );
  }

  return (
    <div className="sa-canvas-form">
      <Field label="确认事项" required>
        <Input
          size="small"
          disabled={disabled}
          value={safe.title ?? ""}
          onChange={(event) => set("title", event.target.value)}
        />
      </Field>
      <Field label="补充说明" stacked>
        <Input.TextArea
          size="small"
          autoSize={{ minRows: 2, maxRows: 6 }}
          disabled={disabled}
          value={safe.description ?? ""}
          placeholder="告诉操作人员需要确认或交接什么"
          onChange={(event) => set("description", event.target.value)}
        />
      </Field>
      <Field label="超时后">
        <Select
          size="small"
          disabled={disabled}
          style={FULL_WIDTH}
          value={safe.onTimeout || "fail"}
          options={TIMEOUT_POLICIES}
          onChange={(value) => set("onTimeout", value)}
        />
      </Field>
      <Field label="等待上限（秒）">
        <InputNumber
          size="small"
          disabled={disabled}
          min={1}
          max={MAX_STEP_TIMEOUT_SECONDS}
          value={safe.timeoutSeconds ?? 1800}
          onChange={(value) => set("timeoutSeconds", value ?? undefined)}
          style={FULL_WIDTH}
        />
      </Field>
      <Field label="超时自动继续">
        <Switch
          size="small"
          disabled={disabled}
          checked={Boolean(safe.autoContinue)}
          onChange={(value) => set("autoContinue", value)}
        />
      </Field>
    </div>
  );
}

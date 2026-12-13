import React from "react";
import { Input, InputNumber, Switch } from "antd";
import { useCanvasActions } from "../canvasKit/canvasContext";
import SchemaFields, { Field, JsonField } from "./SchemaFields";
import {
  WAIT_SECONDS_DEFAULT,
  findAction,
  findTaskType,
  isTaskNode,
} from "./deviceCanvasNodes";
import RamanCaptureField from "./RamanCaptureField";
import { MAX_WAIT_SECONDS } from "./deviceCanvasModel";
import { setPath } from "./valueUtils";

const FULL_WIDTH = { width: "100%" };
const MAX_TASK_TIMEOUT_SECONDS = 604800;

/**
 * 列出可以引用的前序步骤。
 *
 * Args:
 *     previousNodes: 链上靠前的节点。
 *     catalog: 设备能力目录。
 *
 * Returns:
 *     引用选项，每项含 stepId、title 与点选后插入的文本。
 */
function buildReferences(previousNodes, catalog) {
  return (previousNodes || []).map((node) => {
    const task = isTaskNode(catalog, node.data);
    return {
      stepId: node.id,
      title: node.data?.displayName || node.id,
      insert: task ? `\${${node.id}.task_id}` : `\${${node.id}.`,
    };
  });
}

/**
 * 需要用专用表单的参数：键是参数路径。
 *
 * 历史接口设备按动作匹配，能力键在同类设备间共用，所以不限定设备。
 * 经设备网关接入的设备没有专属动作，按厂商前缀加任务类型匹配：它的采集
 * 节点是标准任务节点，任务参数里的 capture 用同一个专用表单。
 *
 * Args:
 *     data: 节点数据。
 *     taskNode: 是否是标准设备的任务节点。
 *
 * Returns:
 *     参数路径到组件的映射。
 */
function buildOverrides(data, taskNode = false) {
  const isRamanCapture = taskNode
    ? String(data?.actionKey || "").startsWith("raman.") &&
      data?.params?.task_type === "capture"
    : data?.actionKey === "raman.capture";
  if (isRamanCapture) {
    return { capture: RamanCaptureField };
  }
  return {};
}

/**
 * 能力节点与等待节点的配置表单。
 *
 * Args:
 *     props.type: 节点类型，capability 或 wait。
 *     props.data: 节点数据。
 *     props.disabled: 只读时为 true。
 *     props.onChange: 字段变化回调，参数是增量补丁。
 *     props.previousNodes: 链上靠前的节点，供参数引用使用。
 *
 * Returns:
 *     表单元素。
 */
export default function CapabilityNodeForm({
  type,
  data,
  disabled = false,
  onChange,
  previousNodes = [],
}) {
  const { catalog } = useCanvasActions() || {};
  const safe = data || {};
  const references = buildReferences(previousNodes, catalog);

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

  /**
   * 更新 params 里的一个参数。
   *
   * Args:
   *     path: 参数路径。
   *     value: 新值。
   */
  function setParam(path, value) {
    set("params", setPath(safe.params || {}, path, value));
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
      </div>
    );
  }

  const task = isTaskNode(catalog, safe);
  const action = findAction(catalog, safe.actionKey);
  const taskType = task ? findTaskType(catalog, safe.params?.task_type) : null;
  const waitForDone = safe.params?.wait_until_done !== false;

  return (
    <div className="sa-canvas-form">
      <Field label="步骤名称">
        <Input
          size="small"
          disabled={disabled}
          value={safe.displayName ?? ""}
          onChange={(event) => set("displayName", event.target.value)}
        />
      </Field>
      {task ? (
        <>
          <div className="dc-group-title">任务参数</div>
          {catalog?.info_available === false ? (
            <>
              <Field label="任务类型">
                <Input
                  size="small"
                  disabled={disabled}
                  value={safe.params?.task_type ?? ""}
                  placeholder="设备信息暂不可用，请填写任务类型标识"
                  onChange={(event) => setParam("task_type", event.target.value)}
                />
              </Field>
              <Field label="params" stacked>
                <JsonField
                  value={safe.params?.params}
                  onChange={(value) => setParam("params", value)}
                  disabled={disabled}
                />
              </Field>
            </>
          ) : taskType ? (
            <SchemaFields
              schema={taskType.params_schema}
              value={safe.params?.params || {}}
              onChange={(path, value) =>
                setParam(path ? `params.${path}` : "params", value)
              }
              disabled={disabled}
              references={references}
              depth={1}
              overrides={buildOverrides(safe, true)}
            />
          ) : (
            <div className="dc-hint">这个任务的参数定义暂不可用</div>
          )}
          <div className="dc-group-title">执行方式</div>
          <Field label="创建后立即启动">
            <Switch
              size="small"
              disabled={disabled}
              checked={safe.params?.auto_start !== false}
              onChange={(value) => setParam("auto_start", value)}
            />
          </Field>
          <Field label="设备端方法">
            <Input
              size="small"
              disabled={disabled}
              value={safe.params?.method_id ?? ""}
              placeholder="可选"
              onChange={(event) => setParam("method_id", event.target.value)}
            />
          </Field>
          <Field label="备注">
            <Input
              size="small"
              disabled={disabled}
              value={safe.params?.remark ?? ""}
              onChange={(event) => setParam("remark", event.target.value)}
            />
          </Field>
          <div className="dc-group-title">等待策略</div>
          <Field label="等到任务完成">
            <Switch
              size="small"
              disabled={disabled}
              checked={waitForDone}
              onChange={(value) => setParam("wait_until_done", value)}
            />
          </Field>
          <Field label="轮询间隔（秒）">
            <InputNumber
              size="small"
              disabled={disabled || !waitForDone}
              min={1}
              value={safe.params?.poll_interval_seconds ?? 5}
              onChange={(value) => setParam("poll_interval_seconds", value ?? undefined)}
              style={FULL_WIDTH}
            />
          </Field>
          <Field label="最长等待（秒）">
            <InputNumber
              size="small"
              disabled={disabled || !waitForDone}
              min={1}
              max={MAX_TASK_TIMEOUT_SECONDS}
              value={safe.params?.timeout_seconds ?? 3600}
              onChange={(value) => setParam("timeout_seconds", value ?? undefined)}
              style={FULL_WIDTH}
            />
          </Field>
          <Field label="超时后停止任务">
            <Switch
              size="small"
              disabled={disabled || !waitForDone}
              checked={safe.params?.stop_on_timeout !== false}
              onChange={(value) => setParam("stop_on_timeout", value)}
            />
          </Field>
        </>
      ) : (
        <>
          <div className="dc-group-title">参数</div>
          <SchemaFields
            schema={action?.parameter_schema || { type: "object" }}
            value={safe.params || {}}
            onChange={setParam}
            disabled={disabled}
            references={references}
            overrides={buildOverrides(safe)}
          />
        </>
      )}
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

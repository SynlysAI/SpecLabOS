import React, { useEffect, useState } from "react";
import { Modal, Spin, Tag, Typography, message } from "antd";
import { PictureOutlined } from "@ant-design/icons";
import { fetchSmartAccessDevices } from "../../services/smartaccessCanvasApi";
import { fetchDevices, resolveDeviceImageUrl } from "../../services/deviceApi";
// 样式随组件走：模板列表页不是画布页，也要用这个选设备窗口
import "./canvas-kit.css";

/**
 * 新建工作流的第一步：选设备。SmartAccess 接入和 API 接入的设备都能选，按接入方式分组。
 *
 * Args:
 *     props.open: 是否显示。
 *     props.onCancel: 取消回调。
 *     props.onConfirm: 确认回调，参数是选中的设备 candidate。
 *     props.kinds: 显示哪些接入方式，取 smartaccess、api。
 *     props.description: 弹窗顶部的说明文字。
 *
 * Returns:
 *     弹窗元素。
 */
export default function DevicePicker({
  open,
  onCancel,
  onConfirm,
  kinds = ["smartaccess", "api"],
  description = "先选一台设备，画布里的能力与参数定义来自这台设备。",
}) {
  const [smartAccessDevices, setSmartAccessDevices] = useState([]);
  const [apiDevices, setApiDevices] = useState([]);
  const [loading, setLoading] = useState(false);
  // 选中项按"接入方式:设备标识"记录：两类设备的标识可能相同，只按标识会串选
  const [selectedId, setSelectedId] = useState("");

  const showSmartAccess = kinds.includes("smartaccess");
  const showApi = kinds.includes("api");

  useEffect(() => {
    if (!open) {
      return undefined;
    }
    let cancelled = false;
    setLoading(true);
    const requests = [];
    if (showSmartAccess) {
      requests.push(fetchSmartAccessDevices());
    }
    if (showApi) {
      requests.push(fetchDevices({ includeSmartAccess: false }));
    }
    Promise.allSettled(requests)
      .then((results) => {
        if (cancelled) {
          return;
        }
        let index = 0;
        if (showSmartAccess) {
          const saResult = results[index];
          index += 1;
          setSmartAccessDevices(saResult.status === "fulfilled" ? saResult.value : []);
          if (saResult.status === "rejected") {
            message.error("SmartAccess 设备列表加载失败");
          }
        }
        if (showApi) {
          const apiResult = results[index];
          setApiDevices(apiResult.status === "fulfilled" ? apiResult.value : []);
          if (apiResult.status === "rejected") {
            message.error("API 接入设备列表加载失败");
          }
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [open]);

  const candidates = [
    ...(showSmartAccess
      ? smartAccessDevices.map((item) => ({
          kind: "smartaccess",
          id: `smartaccess:${item.device_id}`,
          key: item.device_id,
          device_id: item.device_id,
          name: item.name || item.device_id,
          image_url: item.image_url,
          node_id: item.node_id,
          anchors_revision: item.anchors_revision,
          disabled: !item.anchors_revision,
          disabledReason: "未发布锚点配置，请在站端重新发布",
        }))
      : []),
    ...(showApi
      ? apiDevices.map((item) => ({
          kind: "api",
          id: `api:${item.key}`,
          key: item.key,
          device_id: item.key,
          name: item.name,
          image_url: item.image_url,
          disabled: !item.enabled || item.permission !== "control",
          disabledReason: !item.enabled ? "设备未启用" : "无控制权限",
        }))
      : []),
  ];
  const selected = candidates.find((item) => item.id === selectedId && !item.disabled) || null;

  /**
   * 渲染一组设备。
   *
   * Args:
   *     title: 分组标题。
   *     items: 设备 candidate 列表。
   *     emptyText: 没有设备时的提示。
   */
  function renderGroup(title, items, emptyText) {
    return (
      <>
        <div className="sa-canvas-picker__group-title">{title}</div>
        <div className="sa-canvas-picker__list">
          {items.length === 0 && !loading ? (
            <div className="sa-canvas-picker__empty">{emptyText}</div>
          ) : null}
          {items.map((item) => {
            const className = [
              "sa-canvas-picker__item",
              item.disabled ? "is-disabled" : "",
              selected && selected.id === item.id ? "is-selected" : "",
            ]
              .filter(Boolean)
              .join(" ");
            return (
              <div
                key={`${item.kind}:${item.key}`}
                className={className}
                onClick={() => {
                  if (!item.disabled) {
                    setSelectedId(item.id);
                  }
                }}
              >
                <div className="sa-canvas-picker__thumb">
                  {item.image_url ? (
                    <img src={resolveDeviceImageUrl(item.image_url)} alt="" />
                  ) : (
                    <PictureOutlined />
                  )}
                </div>
                <div className="sa-canvas-picker__body">
                  <div className="sa-canvas-picker__name">{item.name}</div>
                  {item.kind === "smartaccess" ? (
                    <div className="sa-canvas-picker__meta">
                      执行端 {item.node_id || "--"}
                    </div>
                  ) : null}
                  <Tag color={item.disabled ? "default" : item.kind === "api" ? "geekblue" : "blue"}>
                    {item.disabled
                      ? item.disabledReason
                      : item.kind === "api"
                        ? "API 接入"
                        : "锚点已发布"}
                  </Tag>
                </div>
              </div>
            );
          })}
        </div>
      </>
    );
  }

  return (
    <Modal
      title="选择设备"
      rootClassName="sa-canvas-picker-modal"
      open={open}
      onCancel={onCancel}
      okText="开始编排"
      okButtonProps={{ disabled: !selected }}
      onOk={() => onConfirm(selected)}
      width={720}
      destroyOnClose
    >
      <Typography.Paragraph type="secondary">{description}</Typography.Paragraph>
      <Spin spinning={loading}>
        {showSmartAccess &&
          renderGroup(
            "SmartAccess 接入",
            candidates.filter((item) => item.kind === "smartaccess"),
            "还没有已发布的设备，请先在 SmartAccess 站端的设备接入页点「发布」"
          )}
        {showApi &&
          renderGroup("API 接入", candidates.filter((item) => item.kind === "api"), "没有 API 接入的设备")}
      </Spin>
    </Modal>
  );
}

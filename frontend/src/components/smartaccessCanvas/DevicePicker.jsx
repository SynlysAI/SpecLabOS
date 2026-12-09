import React, { useEffect, useState } from "react";
import { Modal, Spin, Tag, Typography, message } from "antd";
import { PictureOutlined } from "@ant-design/icons";
import {
  fetchSmartAccessDevices,
} from "../../services/smartaccessCanvasApi";
import { fetchDevices, resolveDeviceImageUrl } from "../../services/deviceApi";

/**
 * 新建工作流的第一步：选设备。SmartAccess 接入的可用，API 接入的置灰。
 *
 * Args:
 *     props.open: 是否显示。
 *     props.onCancel: 取消回调。
 *     props.onConfirm: 确认回调，参数为选中的 SmartAccess 设备。
 *
 * Returns:
 *     弹窗元素。
 */
export default function DevicePicker({ open, onCancel, onConfirm }) {
  const [saDevices, setSaDevices] = useState([]);
  const [apiDevices, setApiDevices] = useState([]);
  const [loading, setLoading] = useState(false);
  const [selectedId, setSelectedId] = useState("");

  useEffect(() => {
    if (!open) {
      return undefined;
    }
    let cancelled = false;
    setLoading(true);
    Promise.allSettled([
      fetchSmartAccessDevices(),
      fetchDevices({ includeSmartAccess: false }),
    ])
      .then(([saResult, apiResult]) => {
        if (cancelled) {
          return;
        }
        setSaDevices(saResult.status === "fulfilled" ? saResult.value : []);
        setApiDevices(apiResult.status === "fulfilled" ? apiResult.value : []);
        if (saResult.status === "rejected") {
          message.error("SmartAccess 设备列表加载失败");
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

  const selected = saDevices.find((item) => item.device_id === selectedId) || null;

  return (
    <Modal
      title="选择设备"
      open={open}
      onCancel={onCancel}
      okText="开始编排"
      okButtonProps={{ disabled: !selected }}
      onOk={() => onConfirm(selected)}
      width={720}
      destroyOnClose
    >
      <Typography.Paragraph type="secondary">
        先选一台设备，画布里的视图与锚点来自它在站端发布的锚点配置。
      </Typography.Paragraph>
      <Spin spinning={loading}>
        <div className="sa-canvas-picker__group-title">SmartAccess 接入</div>
        <div className="sa-canvas-picker__list">
          {saDevices.length === 0 && !loading ? (
            <div className="sa-canvas-picker__empty">
              还没有已发布的设备，请先在 SmartAccess 站端的设备接入页点「发布」
            </div>
          ) : null}
          {saDevices.map((item) => {
            const disabled = !item.anchors_revision;
            const className = [
              "sa-canvas-picker__item",
              disabled ? "is-disabled" : "",
              selectedId === item.device_id ? "is-selected" : "",
            ]
              .filter(Boolean)
              .join(" ");
            return (
              <div
                key={item.device_id}
                className={className}
                onClick={() => {
                  if (!disabled) {
                    setSelectedId(item.device_id);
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
                  <div className="sa-canvas-picker__name">
                    {item.name || item.device_id}
                  </div>
                  <div className="sa-canvas-picker__meta">
                    执行端 {item.node_id || "--"}
                  </div>
                  {disabled ? (
                    <Tag>未发布锚点配置，请在站端重新发布</Tag>
                  ) : (
                    <Tag color="blue">锚点已发布</Tag>
                  )}
                </div>
              </div>
            );
          })}
        </div>
        <div className="sa-canvas-picker__group-title">API 接入</div>
        <div className="sa-canvas-picker__list">
          {apiDevices.length === 0 && !loading ? (
            <div className="sa-canvas-picker__empty">没有 API 接入的设备</div>
          ) : null}
          {apiDevices.map((item) => (
            <div key={item.key} className="sa-canvas-picker__item is-disabled">
              <div className="sa-canvas-picker__body">
                <div className="sa-canvas-picker__name">{item.name}</div>
                <Tag>后续支持</Tag>
              </div>
            </div>
          ))}
        </div>
      </Spin>
    </Modal>
  );
}

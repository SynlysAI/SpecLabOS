import React, { useEffect, useMemo, useState } from "react";
import { Empty, Modal, Select, Tag } from "antd";
import { anchorsForView, deviceViews } from "./canvasModel";
import { resolveDeviceImageUrl } from "../../services/deviceApi";

/**
 * 把 0~1 的比例裁剪到合法区间后转成百分比文本。
 *
 * Args:
 *     value: 比例值。
 *
 * Returns:
 *     百分比文本。
 */
function percent(value) {
  const clamped = Math.max(0, Math.min(1, Number(value) || 0));
  return `${(clamped * 100).toFixed(3)}%`;
}

/**
 * 把锚点区域换算成相对截图的百分比定位。
 *
 * 优先用归一化坐标；旧配置只有像素坐标时，按视图记录的截图尺寸换算。
 *
 * Args:
 *     anchor: 锚点定义。
 *     view: 锚点所在的视图定义。
 *
 * Returns:
 *     { left, top, width, height } 百分比样式；无法换算时返回 null。
 */
export function anchorBoxStyle(anchor, view) {
  const region = anchor?.action_region;
  const normalized = region?.normalized;
  if (normalized && normalized.width > 0 && normalized.height > 0) {
    return {
      left: percent(normalized.x),
      top: percent(normalized.y),
      width: percent(normalized.width),
      height: percent(normalized.height),
    };
  }
  const pixel = region?.pixel;
  const size = view?.screenshot_size || view?.window_signature?.screenshot_size;
  if (pixel && pixel.width > 0 && pixel.height > 0 && size?.width && size?.height) {
    return {
      left: percent(pixel.x / size.width),
      top: percent(pixel.y / size.height),
      width: percent(pixel.width / size.width),
      height: percent(pixel.height / size.height),
    };
  }
  return null;
}

/**
 * 视图截图预览：显示站端上传的校准截图，并把该视图下的锚点区域叠加在截图上。
 * 选中节点的锚点高亮；点击截图里的锚点框或右侧列表可直接切换节点使用的锚点。
 *
 * Args:
 *     props.open: 是否显示。
 *     props.viewId: 打开时聚焦的视图。
 *     props.anchors: 设备锚点配置。
 *     props.viewImages: 视图 ID 到截图访问地址的映射。
 *     props.selectedAnchorId: 当前节点选中的锚点 ID。
 *     props.readOnly: 只读时为 true，不响应点选。
 *     props.onCancel: 关闭回调。
 *     props.onPick: 点选锚点的回调，参数为 (视图 ID, 锚点 ID)。
 *
 * Returns:
 *     弹窗元素。
 */
export default function AnchorPreviewModal({
  open,
  viewId,
  anchors,
  viewImages,
  selectedAnchorId,
  readOnly = false,
  onCancel,
  onPick,
}) {
  const views = useMemo(() => deviceViews(anchors), [anchors]);
  const [currentView, setCurrentView] = useState(viewId || "main");
  const [hoverId, setHoverId] = useState("");

  useEffect(() => {
    if (open) {
      setCurrentView(viewId || "main");
      setHoverId("");
    }
  }, [open, viewId]);

  const imageUrl = resolveDeviceImageUrl(viewImages?.[currentView] || "");
  const viewDef = useMemo(
    () =>
      (Array.isArray(anchors?.views) ? anchors.views : []).find(
        (item) => String(item?.view_id || "") === currentView
      ) || null,
    [anchors, currentView]
  );
  const list = useMemo(
    () => anchorsForView(anchors, currentView),
    [anchors, currentView]
  );
  const hasAnyImage = Object.keys(viewImages || {}).length > 0;

  /**
   * 选用一个锚点；只读时不响应。
   *
   * Args:
   *     anchorId: 锚点 ID。
   */
  function pick(anchorId) {
    if (readOnly) {
      return;
    }
    onPick?.(currentView, anchorId);
  }

  return (
    <Modal
      open={open}
      onCancel={onCancel}
      footer={null}
      width={980}
      destroyOnClose
      title={
        <span className="sa-canvas-preview__title">
          视图截图与锚点位置
          <span className="sa-canvas-preview__subtitle">
            截图来自站端发布时的校准画面
          </span>
        </span>
      }
    >
      <div className={`sa-canvas-preview${readOnly ? " is-readonly" : ""}`}>
        <div className="sa-canvas-preview__bar">
          <span className="sa-canvas-preview__label">视图</span>
          <Select
            size="small"
            value={currentView}
            options={views.map((id) => ({
              value: id,
              label: viewImages?.[id] ? id : `${id}（无截图）`,
            }))}
            onChange={setCurrentView}
            style={{ width: 220 }}
          />
          <span className="sa-canvas-preview__hint">
            {readOnly
              ? "只读查看：框为该视图下的锚点区域"
              : "点击截图里的锚点框即可选用"}
          </span>
        </div>
        {!hasAnyImage ? (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description="该设备没有上传视图截图，请在 SmartAccess 站端重新发布设备"
          />
        ) : !imageUrl ? (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={`视图「${currentView}」没有截图，请切换其他视图或在站端重新发布`}
          />
        ) : (
          <div className="sa-canvas-preview__body">
            <div className="sa-canvas-preview__stage">
              <div className="sa-canvas-preview__frame">
                <img
                  className="sa-canvas-preview__img"
                  src={imageUrl}
                  alt={`视图 ${currentView}`}
                  draggable={false}
                />
                {list.map((anchor) => {
                  const box = anchorBoxStyle(anchor, viewDef);
                  if (!box) {
                    return null;
                  }
                  const anchorId = String(anchor.id);
                  const selected = anchorId === String(selectedAnchorId || "");
                  const hovered = anchorId === hoverId;
                  // 贴近截图顶边的锚点，标签放到框下方，避免被裁掉
                  const labelBelow = parseFloat(box.top) < 4;
                  const className = [
                    "sa-canvas-preview__box",
                    selected ? "is-selected" : "",
                    hovered ? "is-hovered" : "",
                    labelBelow ? "is-label-below" : "",
                  ]
                    .filter(Boolean)
                    .join(" ");
                  return (
                    <div
                      key={anchorId}
                      className={className}
                      style={box}
                      title={anchor.notes ? `${anchorId}：${anchor.notes}` : anchorId}
                      onMouseEnter={() => setHoverId(anchorId)}
                      onMouseLeave={() => setHoverId("")}
                      onClick={() => pick(anchorId)}
                    >
                      {(selected || hovered) && (
                        <span className="sa-canvas-preview__box-label">{anchorId}</span>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
            <div className="sa-canvas-preview__list">
              {list.length === 0 ? (
                <div className="sa-canvas-preview__list-empty">该视图没有锚点</div>
              ) : (
                list.map((anchor) => {
                  const anchorId = String(anchor.id);
                  const selected = anchorId === String(selectedAnchorId || "");
                  const className = [
                    "sa-canvas-preview__item",
                    selected ? "is-selected" : "",
                    anchorId === hoverId ? "is-hovered" : "",
                  ]
                    .filter(Boolean)
                    .join(" ");
                  return (
                    <div
                      key={anchorId}
                      className={className}
                      title={anchor.notes || anchorId}
                      onMouseEnter={() => setHoverId(anchorId)}
                      onMouseLeave={() => setHoverId("")}
                      onClick={() => pick(anchorId)}
                    >
                      <span className="sa-canvas-preview__item-name">{anchorId}</span>
                      {selected && <Tag color="blue">当前</Tag>}
                    </div>
                  );
                })
              )}
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
}

"""设备发现：从设备网关拉取托管设备清单，并注册进平台。"""

import logging
import os
import threading
from typing import Any, Callable

import requests

from app.adapters.standard_api_config import unregister_standard_device
from app.adapters.standard_capabilities import standard_capability_keys
from app.adapters.standard_onboarding import onboard_standard_device
from app.core.config import DeviceItemSettings, GatewaySettings, get_settings
from app.devices.registry import (
    get_device,
    list_devices,
    unregister_capability,
    unregister_device,
)
from app.services.device_catalog_service import invalidate_device_info_cache

logger = logging.getLogger(__name__)

GATEWAY_TIMEOUT_SECONDS = 5.0
# 设备清单条目必须带的字段
REQUIRED_FIELDS = ("device_id", "vendor", "category", "base_path")


class GatewayUnreachable(Exception):
    """设备网关不可达、鉴权失败，或返回的内容不合法。"""


def fetch_gateway_devices(settings: GatewaySettings) -> list[dict]:
    """向设备网关拉取托管设备清单。

    Args:
        settings: 网关配置。

    Returns:
        清单里的条目，每项是一个字典。

    Raises:
        GatewayUnreachable: 连不上、鉴权失败，或返回的内容不是清单。
    """
    token = os.environ.get(settings.token_env, "").strip() if settings.token_env else ""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    url = f"{settings.url.rstrip('/')}/api/v1/devices"
    try:
        response = requests.get(url, headers=headers, timeout=GATEWAY_TIMEOUT_SECONDS)
        response.raise_for_status()
        payload = response.json()
    except requests.exceptions.HTTPError as exc:
        status = getattr(getattr(exc, "response", None), "status_code", 0)
        if status in (401, 403):
            raise GatewayUnreachable("设备网关认证失败，请检查令牌") from exc
        raise GatewayUnreachable(f"设备网关不可达：HTTP {status}") from exc
    except requests.exceptions.RequestException as exc:
        raise GatewayUnreachable(f"设备网关不可达：{exc}") from exc
    except ValueError as exc:
        raise GatewayUnreachable("设备网关返回的不是 JSON") from exc
    data = payload.get("data") if isinstance(payload, dict) else None
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise GatewayUnreachable("设备网关返回的清单格式不正确")
    return list(items)


class GatewaySyncService:
    """从设备网关发现设备：增量注册、更新与注销。"""

    def __init__(
        self, fetcher: Callable[[GatewaySettings], list[dict]] | None = None
    ) -> None:
        """初始化同步服务。

        Args:
            fetcher: 拉取清单的函数，入参是网关配置；测试时可替换。
        """
        self._fetcher = fetcher or fetch_gateway_devices
        self._lock = threading.Lock()
        # 上一次同步到的清单：设备标识 → 条目
        self._snapshot: dict[str, dict[str, Any]] = {}

    def sync(self) -> dict[str, Any]:
        """同步一次。

        没配网关地址时什么都不做；网关不可达时保留上一次的清单。

        Returns:
            {"skipped": 原因}、{"error": 原因}，或 {"synced": [...], "removed": [...]}。
        """
        # 延迟导入：装配模块会导入本模块，放在顶层会循环引用
        from app.runtime import ensure_device_registry_loaded

        settings = get_settings()
        if not settings.gateway.url.strip():
            return {"skipped": "未配置设备网关"}
        with self._lock:
            ensure_device_registry_loaded()
            try:
                items = self._fetcher(settings.gateway)
            except GatewayUnreachable as exc:
                logger.warning("设备网关同步失败，保留上一次的设备清单：%s", exc)
                return {"error": str(exc)}
            return self._apply(settings.gateway, items)

    def gateway_device_ids(self) -> set[str]:
        """返回当前由网关注册的设备标识。

        Returns:
            设备标识集合。
        """
        return set(self._snapshot)

    @staticmethod
    def _cleanup_unused_capabilities(vendor: str) -> None:
        """回收已没有任何设备使用的厂商标准能力键。

        Args:
            vendor: 厂商标识。
        """
        vendor = vendor.strip()
        if not vendor:
            return
        keys = set(standard_capability_keys(vendor))
        in_use = any(
            keys.intersection(device.capabilities) for device in list_devices()
        )
        if not in_use:
            for key in keys:
                unregister_capability(key)

    def _apply(
        self, settings: GatewaySettings, items: list[dict]
    ) -> dict[str, list[str]]:
        """把清单与上一次的比较：注册新增与变化的，注销消失的。

        Args:
            settings: 网关配置。
            items: 网关返回的清单。

        Returns:
            {"synced": [...], "removed": [...]}。
        """
        desired: dict[str, dict[str, Any]] = {}
        for item in items:
            if not isinstance(item, dict):
                logger.error("设备网关清单里有一条不是对象，已跳过：%r", item)
                continue
            missing = [
                field for field in REQUIRED_FIELDS if not str(item.get(field) or "").strip()
            ]
            if missing:
                logger.error(
                    "设备网关清单里有一条缺少必需字段（%s），已跳过：%s",
                    ", ".join(missing),
                    item.get("device_id") or item,
                )
                continue
            desired[str(item["device_id"]).strip()] = item
        synced: list[str] = []
        removed: list[str] = []
        for device_id, item in desired.items():
            previous = self._snapshot.get(device_id)
            if item != previous:
                self._register(settings, item)
                synced.append(device_id)
                if previous is not None:
                    old_vendor = str(previous.get("vendor") or "").strip()
                    new_vendor = str(item["vendor"]).strip()
                    if old_vendor and old_vendor != new_vendor:
                        self._cleanup_unused_capabilities(old_vendor)
        for device_id, previous in self._snapshot.items():
            if device_id not in desired:
                self._unregister(device_id, str(previous.get("vendor") or "").strip())
                removed.append(device_id)
        self._snapshot = desired
        return {"synced": synced, "removed": removed}

    def _register(self, settings: GatewaySettings, item: dict[str, Any]) -> None:
        """把清单里的一条注册成标准接口设备，并把接口地址指向网关。

        Args:
            settings: 网关配置。
            item: 清单条目。
        """
        device_id = str(item["device_id"]).strip()
        if device_id not in self._snapshot and get_device(device_id) is not None:
            logger.warning("设备 %s 同时存在于内置模块与设备网关，已采用网关的", device_id)
        base_path = str(item["base_path"]).strip()
        if not base_path.startswith("/"):
            base_path = f"/{base_path}"
        settings_item = DeviceItemSettings(
            enabled=None,
            endpoints={
                "base_url": f"{settings.url.rstrip('/')}{base_path}",
                "auth_token_env": settings.token_env,
            },
            status_timeout_seconds=_to_float(item.get("status_timeout_seconds")),
        )
        existing = get_settings().devices.items.get(device_id)
        if existing is not None:
            settings_item = existing.model_copy(
                update={
                    "endpoints": settings_item.endpoints,
                    "status_timeout_seconds": settings_item.status_timeout_seconds,
                }
            )
        get_settings().devices.items[device_id] = settings_item
        onboard_standard_device(
            device_id=device_id,
            vendor=str(item["vendor"]).strip(),
            category=str(item["category"]).strip(),
            device_type=str(item.get("device_type") or ""),
            name=str(item.get("name") or ""),
            location=str(item.get("location") or ""),
            display_order=_to_int(item.get("display_order")),
            sim_mode=bool(item.get("sim")),
        )
        invalidate_device_info_cache(device_id)

    def _unregister(self, device_id: str, vendor: str) -> None:
        """注销一台由网关注册的设备。

        保留运维本地配置的图片与启用开关，只清除网关写入的连接信息；
        能力键按厂商共用，别的设备还在用时不注销。

        Args:
            device_id: 设备标识。
            vendor: 厂商标识。
        """
        unregister_device(device_id)
        unregister_standard_device(device_id)
        invalidate_device_info_cache(device_id)
        item = get_settings().devices.items.pop(device_id, None)
        if item is not None and (item.image or item.enabled is not None):
            get_settings().devices.items[device_id] = item.model_copy(
                update={"endpoints": {}, "status_timeout_seconds": None}
            )
        self._cleanup_unused_capabilities(vendor)


def _to_int(value: Any) -> int | None:
    """把清单里的值转成整数。

    Args:
        value: 清单里的值。

    Returns:
        整数；不是数字时为 None。
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


def _to_float(value: Any) -> float | None:
    """把清单里的值转成浮点数。

    Args:
        value: 清单里的值。

    Returns:
        浮点数；不是数字时为 None。
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)

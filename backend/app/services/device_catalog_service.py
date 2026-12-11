"""设备能力目录：画布节点库与校验的数据来源。"""

import hashlib
import json
import threading
import time
from typing import Any, Callable

from app.adapters.standard_api_config import STANDARD_ADAPTER_TYPE

DEVICE_INFO_TTL_SECONDS = 300.0
# 读取失败后的缓存时间：这段时间内不再重连，直接沿用上一次成功的结果或按 L0 处理
DEVICE_INFO_FAILURE_TTL_SECONDS = 30.0
# 读设备信息用的超时上限：目录会被模板列表、画布、校验、下发反复用到，
# 不能按实例配置的超时（默认 30 秒）去等一台离线设备
DEVICE_INFO_TIMEOUT_SECONDS = 3.0
L0_SUPPORTED_ACTIONS: tuple[str, ...] = ("task.create", "task.stop")

# 值是（过期时刻，设备信息）；设备信息为 None 表示那一次读取失败
_INFO_CACHE: dict[str, tuple[float, dict | None]] = {}
_LAST_GOOD_INFO: dict[str, dict] = {}
_INFO_LOCK = threading.Lock()


def compute_catalog_revision(catalog: dict) -> str:
    """计算能力目录的版本。

    只取影响画布的内容：能力的参数定义和任务类型清单，展示名称变了不算。

    Args:
        catalog: 设备能力目录。

    Returns:
        形如 sha256:<十六进制> 的版本。
    """
    payload = {
        "actions": [
            {
                "action_key": item.get("action_key"),
                "parameter_schema": item.get("parameter_schema"),
            }
            for item in catalog.get("actions") or []
        ],
        "task_types": [
            {
                "task_type": item.get("task_type"),
                "params_schema": item.get("params_schema"),
                "result_schema": item.get("result_schema"),
            }
            for item in catalog.get("task_types") or []
        ],
    }
    serialized = json.dumps(
        payload,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    )
    digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


def is_stale_template(template: dict, catalog: dict | None) -> bool:
    """判断模板记录的能力目录版本是否已被设备当前目录取代。

    Args:
        template: 模板记录，带 catalog_revision。
        catalog: 设备当前的能力目录；取不到时为 None。

    Returns:
        模板与设备都记录了版本且不相等时为 True。标准设备的设备信息取不到时
        目录只是 L0 兜底，版本无从比较，不算待复核。
    """
    revision = str((template or {}).get("catalog_revision") or "")
    if not revision or catalog is None:
        return False
    if catalog.get("info_available") is False:
        return False
    current = str(catalog.get("revision") or "")
    return bool(current) and current != revision


def build_device_catalog(
    device_key: str,
    *,
    info_fetcher: Callable[[str], dict | None] | None = None,
) -> dict | None:
    """构建一台设备的能力目录。

    Args:
        device_key: 设备标识。
        info_fetcher: 读取标准设备信息的函数，入参是设备标识；测试时替换，
            默认调设备接口并缓存。

    Returns:
        能力目录；设备不存在时为 None。
    """
    from app.runtime import get_device_service  # 延迟导入，避免装配时循环引用

    device_service = get_device_service()
    device = device_service.get_device(device_key)
    if device is None:
        return None
    actions = [
        {
            "action_key": capability.capability_key,
            "name": capability.name,
            "description": capability.description,
            "step_mode": capability.step_mode,
            "parameter_schema": capability.parameter_schema,
        }
        for capability in device_service.list_actions(device_key)
    ]
    standard = device.adapter_type == STANDARD_ADAPTER_TYPE
    catalog: dict[str, Any] = {
        "device_key": device.device_id,
        "name": device.name,
        "standard": standard,
        "adapter_type": device.adapter_type or "local",
        "actions": actions,
        "task_types": [],
        "supported_actions": [],
        "info_available": True,
    }
    if standard:
        info = _load_device_info(device.device_id, info_fetcher=info_fetcher)
        if info is None:
            catalog["info_available"] = False
            catalog["supported_actions"] = list(L0_SUPPORTED_ACTIONS)
        else:
            catalog["task_types"] = _normalize_task_types(info.get("task_types"))
            catalog["supported_actions"] = [
                str(item) for item in info.get("capabilities") or []
            ]
    catalog["revision"] = compute_catalog_revision(catalog)
    return catalog


def invalidate_device_info_cache(device_id: str) -> None:
    """使单台标准设备的设备信息缓存失效。

    Args:
        device_id: 设备标识。
    """
    with _INFO_LOCK:
        _INFO_CACHE.pop(device_id, None)
        _LAST_GOOD_INFO.pop(device_id, None)


def clear_device_info_cache() -> None:
    """清空标准设备信息的缓存，测试用。"""
    with _INFO_LOCK:
        _INFO_CACHE.clear()
        _LAST_GOOD_INFO.clear()


def _load_device_info(
    device_id: str,
    *,
    info_fetcher: Callable[[str], dict | None] | None = None,
) -> dict | None:
    """读取标准设备信息。

    成功的结果按缓存有效期复用；失败的结果也缓存一小段时间，避免设备离线时
    每次读目录都重连一次并等到超时。

    Args:
        device_id: 设备标识。
        info_fetcher: 外部传入的读取函数；为 None 时调设备接口并按缓存有效期复用。

    Returns:
        设备信息；取不到时返回上一次成功的结果，从没取到过则为 None。
    """
    if info_fetcher is not None:
        return info_fetcher(device_id)
    with _INFO_LOCK:
        cached = _INFO_CACHE.get(device_id)
        if cached is not None and cached[0] > time.monotonic():
            return _LAST_GOOD_INFO.get(device_id) if cached[1] is None else cached[1]
    info: dict | None = None
    try:
        from app.adapters.standard_api_config import build_standard_client

        client = build_standard_client(device_id)
        info = client.with_timeout(
            min(client.config.timeout_seconds, DEVICE_INFO_TIMEOUT_SECONDS)
        ).get_device_info()
    except Exception:  # noqa: BLE001 - 离线、未配置地址等都按取不到处理
        info = None
    with _INFO_LOCK:
        if info is None:
            _INFO_CACHE[device_id] = (
                time.monotonic() + DEVICE_INFO_FAILURE_TTL_SECONDS,
                None,
            )
            return _LAST_GOOD_INFO.get(device_id)
        _INFO_CACHE[device_id] = (time.monotonic() + DEVICE_INFO_TTL_SECONDS, info)
        _LAST_GOOD_INFO[device_id] = info
        return info


def _normalize_task_types(raw: Any) -> list[dict]:
    """把设备返回的任务类型清单整理成统一形状。

    Args:
        raw: 设备信息里的 task_types。

    Returns:
        每项含 task_type、name、params_schema、result_schema。
    """
    items: list[dict] = []
    for item in raw or []:
        if not isinstance(item, dict) or not item.get("task_type"):
            continue
        schema = item.get("params_schema")
        result_schema = item.get("result_schema")
        items.append(
            {
                "task_type": str(item["task_type"]),
                "name": str(item.get("name") or item["task_type"]),
                "params_schema": schema if isinstance(schema, dict) else {"type": "object"},
                "result_schema": (
                    result_schema if isinstance(result_schema, dict) else {}
                ),
            }
        )
    return items

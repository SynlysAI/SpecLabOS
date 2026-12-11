"""设备网关发现同步测试。"""

import time
from threading import Event, Lock, Thread
from types import SimpleNamespace

import pytest
import requests

from app.adapters.standard_api_config import (
    get_standard_device_spec,
)
from app.adapters.standard_capabilities import standard_capability_keys
from app.core.config import DeviceItemSettings, get_settings
from app.devices import load_builtin_devices
from app.devices.registry import (
    get_capability,
    get_device,
    list_capabilities_by_category,
    register_capability,
    register_device,
    unregister_capability,
)
from app.domain.capability import DeviceCapability
from app.runners.gateway_sync_runner import GatewaySyncRunner
from app.services import device_catalog_service
from app.services import gateway_sync_service as sync_module
from app.services.device_service import DeviceService
from app.services.gateway_sync_service import GatewaySyncService, GatewayUnreachable

GATEWAY = "http://127.0.0.1:8030"
VENDOR = "gwdemo"
CATEGORY = "网关样例设备"


class FakeGateway:
    """假的网关清单来源：测试随时改 items，或让它不可达。"""

    def __init__(self, items: list | None = None) -> None:
        """初始化清单。"""
        self.items = list(items or [])
        self.down = False
        self.calls = 0

    def __call__(self, settings):
        """被同步服务调用时返回清单，或抛不可达。"""
        self.calls += 1
        if self.down:
            raise GatewayUnreachable("设备网关不可达：连接被拒绝")
        return list(self.items)


class FakeResponse:
    """假的 HTTP 响应。"""

    def __init__(self, payload=None, status_code: int = 200) -> None:
        """初始化响应。"""
        self.payload = payload
        self.status_code = status_code

    def raise_for_status(self) -> None:
        """状态码是错误时抛异常，与 requests 的行为一致。"""
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(
                f"{self.status_code} Error", response=self
            )

    def json(self):
        """返回预设的响应体。"""
        if self.payload is None:
            raise ValueError("响应不是 JSON")
        return self.payload


def _entry(device_id: str, **extra) -> dict:
    """构造一条设备清单条目。"""
    return {
        "device_id": device_id,
        "device_type": "GatewayDemo",
        "vendor": VENDOR,
        "model": "Demo",
        "name": f"网关设备 {device_id}",
        "location": "A-100",
        "category": CATEGORY,
        "description": "网关样例设备",
        "sim": True,
        "display_order": 3,
        "status_timeout_seconds": 2,
        "base_path": f"/d/{device_id}",
        "info": {"capabilities": ["task.create"], "task_types": []},
        **extra,
    }


@pytest.fixture
def harness(monkeypatch):
    """提供配置了网关地址的同步服务；用完让它注销掉注册过的所有设备。"""
    load_builtin_devices()
    monkeypatch.setattr(get_settings().gateway, "url", GATEWAY)
    monkeypatch.setattr(get_settings().gateway, "token_env", "DEVICE_GATEWAY_TOKEN")
    monkeypatch.setenv("DEVICE_GATEWAY_TOKEN", "secret-token")
    fake = FakeGateway()
    service = GatewaySyncService(fetcher=fake)
    yield SimpleNamespace(fake=fake, service=service)
    fake.down = False
    fake.items = []
    service.sync()


def test_sync_registers_gateway_devices_as_standard_devices(harness) -> None:
    """清单里的设备被注册成标准接口设备，接口地址指向网关上它的入口。"""
    harness.fake.items = [_entry("gw-demo-01")]

    result = harness.service.sync()

    assert result == {"synced": ["gw-demo-01"], "removed": []}
    device = get_device("gw-demo-01")
    assert device is not None
    assert device.adapter_type == "standard_api"
    assert device.name == "网关设备 gw-demo-01"
    assert device.device_type == "GatewayDemo"
    assert device.category == CATEGORY
    assert device.location == "A-100"
    assert device.display_order == 3
    assert device.sim_mode is True
    item = get_settings().devices.items["gw-demo-01"]
    assert item.endpoints == {
        "base_url": "http://127.0.0.1:8030/d/gw-demo-01",
        "auth_token_env": "DEVICE_GATEWAY_TOKEN",
    }
    assert item.status_timeout_seconds == 2.0


def test_sync_registers_standard_capabilities_and_access_info(harness) -> None:
    """设备的动作是该厂商的一组标准能力，接入信息里的厂商与之对应。"""
    harness.fake.items = [_entry("gw-demo-01")]

    harness.service.sync()

    keys = standard_capability_keys(VENDOR)
    assert get_device("gw-demo-01").capabilities == keys
    actions = DeviceService().list_actions("gw-demo-01")
    assert [item.capability_key for item in actions] == keys
    spec = get_standard_device_spec("gw-demo-01")
    assert spec.vendor == VENDOR
    assert spec.category == CATEGORY
    assert harness.service.gateway_device_ids() == {"gw-demo-01"}


def test_sync_is_skipped_without_gateway_url(monkeypatch) -> None:
    """没配网关地址时不同步，也不去调网关。"""
    monkeypatch.setattr(get_settings().gateway, "url", "")
    fake = FakeGateway([_entry("gw-demo-01")])

    result = GatewaySyncService(fetcher=fake).sync()

    assert result == {"skipped": "未配置设备网关"}
    assert fake.calls == 0
    assert get_device("gw-demo-01") is None


def test_unreachable_gateway_keeps_previous_devices(harness) -> None:
    """网关不可达时同步报错，但保留上一次注册的设备。"""
    harness.fake.items = [_entry("gw-demo-01")]
    assert harness.service.sync()["synced"] == ["gw-demo-01"]
    harness.fake.down = True

    result = harness.service.sync()

    assert result["error"].startswith("设备网关不可达")
    assert get_device("gw-demo-01") is not None
    assert harness.service.gateway_device_ids() == {"gw-demo-01"}


def test_sync_updates_changed_devices_and_removes_vanished(harness) -> None:
    """条目变了会重新注册；清单里消失的设备被注销。"""
    harness.fake.items = [_entry("gw-demo-01"), _entry("gw-demo-02", display_order=5)]
    first = harness.service.sync()
    assert sorted(first["synced"]) == ["gw-demo-01", "gw-demo-02"]

    harness.fake.items = [_entry("gw-demo-02", display_order=6)]
    second = harness.service.sync()

    assert second == {"synced": ["gw-demo-02"], "removed": ["gw-demo-01"]}
    assert get_device("gw-demo-01") is None
    assert get_standard_device_spec("gw-demo-01") is None
    assert "gw-demo-01" not in get_settings().devices.items
    assert get_device("gw-demo-02").display_order == 6
    assert harness.service.gateway_device_ids() == {"gw-demo-02"}


def test_unchanged_devices_are_not_registered_again(harness) -> None:
    """条目没变时不重复注册。"""
    harness.fake.items = [_entry("gw-demo-01")]
    harness.service.sync()

    assert harness.service.sync() == {"synced": [], "removed": []}
    assert harness.fake.calls == 2


def test_sync_skips_malformed_entries_and_registers_the_rest(harness, caplog) -> None:
    """缺必需字段的条目被跳过并记日志，其余设备照常注册，同步不崩。"""
    harness.fake.items = [
        _entry("gw-demo-01"),
        {"device_id": "broken-no-vendor", "category": CATEGORY, "base_path": "/d/x"},
        {"vendor": VENDOR, "category": CATEGORY, "base_path": "/d/x"},
        "根本不是对象",
    ]

    with caplog.at_level("ERROR"):
        result = harness.service.sync()

    assert result == {"synced": ["gw-demo-01"], "removed": []}
    assert get_device("broken-no-vendor") is None
    assert "broken-no-vendor" in caplog.text
    assert "缺少必需字段" in caplog.text
    assert "不是对象" in caplog.text


def test_removing_one_device_keeps_capabilities_shared_by_vendor(harness) -> None:
    """同厂商的两台设备共用一组能力键：注销其中一台，另一台的动作还在。"""
    harness.fake.items = [_entry("gw-demo-01"), _entry("gw-demo-02")]
    harness.service.sync()

    harness.fake.items = [_entry("gw-demo-02")]
    harness.service.sync()

    assert get_device("gw-demo-01") is None
    actions = DeviceService().list_actions("gw-demo-02")
    assert [item.capability_key for item in actions] == standard_capability_keys(VENDOR)


def test_gateway_device_overrides_builtin_device_with_same_id(harness, caplog) -> None:
    """网关设备与内置设备标识相同时采用网关的并记警告；测试结束后把内置设备放回去。"""
    builtin = get_device("lcms_2278")
    assert builtin is not None
    saved_item = get_settings().devices.items.get("lcms_2278")
    try:
        with caplog.at_level("WARNING"):
            harness.fake.items = [_entry("lcms_2278")]
            assert harness.service.sync()["synced"] == ["lcms_2278"]

        assert get_device("lcms_2278").adapter_type == "standard_api"
        assert "lcms_2278" in caplog.text
        assert "同时存在于内置模块与设备网关" in caplog.text
    finally:
        harness.fake.items = []
        harness.service.sync()
        register_device(builtin)
        if saved_item is None:
            get_settings().devices.items.pop("lcms_2278", None)
        else:
            get_settings().devices.items["lcms_2278"] = saved_item


def test_fetch_sends_token_and_reads_envelope(monkeypatch) -> None:
    """拉清单时带上 Bearer 令牌，从包络的 data.items 里原样取回清单。"""
    calls = []

    def fake_get(url, **kwargs):
        """记下请求并返回一条清单。"""
        calls.append((url, kwargs))
        return FakeResponse(
            {"code": 0, "message": "ok", "data": {"items": [_entry("gw-demo-01"), "junk"]}}
        )

    monkeypatch.setattr(get_settings().gateway, "url", GATEWAY)
    monkeypatch.setattr(sync_module.requests, "get", fake_get)
    monkeypatch.setenv("DEVICE_GATEWAY_TOKEN", "secret-token")

    items = sync_module.fetch_gateway_devices(get_settings().gateway)

    assert items == [_entry("gw-demo-01"), "junk"]
    url, kwargs = calls[0]
    assert url == "http://127.0.0.1:8030/api/v1/devices"
    assert kwargs["headers"] == {"Authorization": "Bearer secret-token"}
    assert kwargs["timeout"] == 5.0


def test_fetch_reports_auth_failure_and_unreachable(monkeypatch) -> None:
    """网关返回 401 提示检查令牌；连不上提示不可达；返回不是清单提示格式错误。"""
    settings = get_settings().gateway
    monkeypatch.setattr(get_settings().gateway, "url", GATEWAY)

    monkeypatch.setattr(
        sync_module.requests, "get", lambda url, **kwargs: FakeResponse(status_code=401)
    )
    with pytest.raises(GatewayUnreachable, match="认证失败"):
        sync_module.fetch_gateway_devices(settings)

    def refuse(url, **kwargs):
        """模拟连接被拒绝。"""
        raise requests.exceptions.ConnectionError("refused")

    monkeypatch.setattr(sync_module.requests, "get", refuse)
    with pytest.raises(GatewayUnreachable, match="不可达"):
        sync_module.fetch_gateway_devices(settings)

    monkeypatch.setattr(
        sync_module.requests,
        "get",
        lambda url, **kwargs: FakeResponse({"code": 0, "data": {"items": "不是清单"}}),
    )
    with pytest.raises(GatewayUnreachable, match="格式不正确"):
        sync_module.fetch_gateway_devices(settings)


def test_runner_syncs_at_start_and_stops() -> None:
    """同步线程启动后立刻同步一次，并能正常停止。"""
    fake = FakeGateway([_entry("gw-runner-01")])
    service = GatewaySyncService(fetcher=fake)
    runner = GatewaySyncRunner(service)
    saved_url = get_settings().gateway.url
    get_settings().gateway.url = GATEWAY
    try:
        runner.start()
        deadline = time.monotonic() + 5
        while get_device("gw-runner-01") is None and time.monotonic() < deadline:
            time.sleep(0.02)
        assert fake.calls >= 1
        assert get_device("gw-runner-01") is not None
    finally:
        runner.stop()
        fake.items = []
        service.sync()
        get_settings().gateway.url = saved_url


def test_concurrent_syncs_are_serialized(harness) -> None:
    """两个线程同时对同一个同步服务调用 sync，互斥执行，最大并发在途数为 1。"""
    counter_lock = Lock()
    state = {"in_flight": 0, "max_in_flight": 0, "calls": 0}

    def slow_fetcher(settings):
        """记录在途并发数，短暂停顿以暴露未串行化的并发重叠。

        Args:
            settings: 网关配置。

        Returns:
            含一台设备的清单。
        """
        with counter_lock:
            state["in_flight"] += 1
            state["calls"] += 1
            state["max_in_flight"] = max(state["max_in_flight"], state["in_flight"])
        try:
            time.sleep(0.05)
            return [_entry("gw-demo-01")]
        finally:
            with counter_lock:
                state["in_flight"] -= 1

    service = GatewaySyncService(fetcher=slow_fetcher)
    errors: list[Exception] = []

    def worker() -> None:
        """在子线程里跑一次同步，异常记下来。"""
        try:
            service.sync()
        except Exception as exc:  # noqa: BLE001 - 测试要收集任意异常
            errors.append(exc)

    try:
        threads = [Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        assert errors == []
        assert state["calls"] == 2
        assert state["max_in_flight"] == 1
        assert get_device("gw-demo-01") is not None
    finally:
        service._fetcher = lambda _settings: []
        service.sync()


def test_sync_keeps_local_device_item_overrides(harness) -> None:
    """同步只更新连接信息，运维在本地给设备配的启用开关与图片保留。"""
    get_settings().devices.items["gw-demo-01"] = DeviceItemSettings(
        enabled=False, image="demo.png", endpoints={"old": "x"}
    )
    try:
        harness.fake.items = [_entry("gw-demo-01")]

        harness.service.sync()

        item = get_settings().devices.items["gw-demo-01"]
        assert item.enabled is False
        assert item.image == "demo.png"
        assert item.endpoints == {
            "base_url": "http://127.0.0.1:8030/d/gw-demo-01",
            "auth_token_env": "DEVICE_GATEWAY_TOKEN",
        }
    finally:
        get_settings().devices.items.pop("gw-demo-01", None)


def test_capability_listing_survives_concurrent_registration() -> None:
    """一个线程增删能力时，主线程按分类列能力不应因字典遍历崩溃。"""
    probe_key = f"{VENDOR}.concurrency_probe"
    stop = Event()

    def churn() -> None:
        """反复注册与注销一条临时能力。"""
        probe = DeviceCapability(
            capability_key=probe_key,
            device_category=CATEGORY,
            name="并发探针",
            description="并发遍历能力表的测试探针",
        )
        while not stop.is_set():
            register_capability(probe)
            unregister_capability(probe_key)

    worker = Thread(target=churn)
    worker.start()
    try:
        for _ in range(2000):
            list_capabilities_by_category(CATEGORY)
    finally:
        stop.set()
        worker.join()
        unregister_capability(probe_key)


def test_sync_invalidates_device_info_cache_on_register_and_unregister(harness) -> None:
    """网关同步注册与注销设备时，能力目录里的设备信息缓存与兜底缓存均失效。"""
    device_id = "gw-demo-cache"
    device_catalog_service._INFO_CACHE[device_id] = (time.monotonic() + 300, {"cached": 1})
    device_catalog_service._LAST_GOOD_INFO[device_id] = {"cached": 1}
    try:
        harness.fake.items = [_entry(device_id)]
        harness.service.sync()

        assert device_id not in device_catalog_service._INFO_CACHE
        assert device_id not in device_catalog_service._LAST_GOOD_INFO

        device_catalog_service._INFO_CACHE[device_id] = (time.monotonic() + 300, {"cached": 2})
        device_catalog_service._LAST_GOOD_INFO[device_id] = {"cached": 2}
        harness.fake.items = []
        harness.service.sync()

        assert device_id not in device_catalog_service._INFO_CACHE
        assert device_id not in device_catalog_service._LAST_GOOD_INFO
    finally:
        device_catalog_service._INFO_CACHE.pop(device_id, None)
        device_catalog_service._LAST_GOOD_INFO.pop(device_id, None)


def test_removing_all_devices_of_vendor_cleans_up_capabilities(harness) -> None:
    """同厂商两台设备全部注销后，该厂商的所有能力键均被清理。"""
    harness.fake.items = [_entry("gw-demo-01"), _entry("gw-demo-02")]
    harness.service.sync()

    harness.fake.items = []
    harness.service.sync()

    for key in standard_capability_keys(VENDOR):
        assert get_capability(key) is None


def test_unregister_preserves_local_overrides_and_removes_plain_entries(harness) -> None:
    """注销时保留本地配置的图片与启用开关但清空连接信息；无本地配置的条目被删除。"""
    get_settings().devices.items["gw-local-01"] = DeviceItemSettings(
        enabled=False, image="local.png", endpoints={"old": "x"}
    )
    try:
        harness.fake.items = [_entry("gw-local-01"), _entry("gw-plain-01")]
        harness.service.sync()

        harness.fake.items = []
        harness.service.sync()

        preserved = get_settings().devices.items.get("gw-local-01")
        assert preserved is not None
        assert preserved.enabled is False
        assert preserved.image == "local.png"
        assert preserved.endpoints == {}
        assert preserved.status_timeout_seconds is None
        assert "gw-plain-01" not in get_settings().devices.items
    finally:
        get_settings().devices.items.pop("gw-local-01", None)
        get_settings().devices.items.pop("gw-plain-01", None)


def test_vendor_change_reclaims_old_vendor_capabilities(harness) -> None:
    """同一台设备的厂商变更后，设备动作切换到新厂商且旧厂商无人使用的能力键被回收。"""
    harness.fake.items = [_entry("gw-demo-01", vendor="gwdemo")]
    harness.service.sync()
    assert get_capability("gwdemo.task_create") is not None

    harness.fake.items = [_entry("gw-demo-01", vendor="gwdemo2")]
    harness.service.sync()

    actions = DeviceService().list_actions("gw-demo-01")
    assert [item.capability_key for item in actions] == standard_capability_keys("gwdemo2")
    assert get_capability("gwdemo.task_create") is None


def test_sync_is_skipped_when_gateway_url_is_whitespace(monkeypatch) -> None:
    """gateway.url 为纯空白时视作未配置，返回 skipped 且不调用 fetcher。"""
    monkeypatch.setattr(get_settings().gateway, "url", "   \t  ")
    fake = FakeGateway([_entry("gw-demo-01")])

    result = GatewaySyncService(fetcher=fake).sync()

    assert "skipped" in result
    assert fake.calls == 0
    assert get_device("gw-demo-01") is None


def test_startup_hook_skips_gateway_sync_runner_when_url_blank(monkeypatch) -> None:
    """应用启动钩子在 gateway.url 为空或纯空白时不启动同步线程，非空时才启动。"""
    import app.api.app_factory as app_factory
    from main import app

    started = {"count": 0}

    class SpyRunner:
        """记录 start 调用次数的假同步线程。"""

        def start(self) -> None:
            """记录一次启动调用。"""
            started["count"] += 1

    monkeypatch.setattr(app_factory, "get_gateway_sync_runner", lambda: SpyRunner())
    hook = next(fn for fn in app.router.on_startup if fn.__name__ == "_start_gateway_sync")

    monkeypatch.setattr(get_settings().gateway, "url", "   ")
    hook()
    assert started["count"] == 0

    monkeypatch.setattr(get_settings().gateway, "url", GATEWAY)
    hook()
    assert started["count"] == 1

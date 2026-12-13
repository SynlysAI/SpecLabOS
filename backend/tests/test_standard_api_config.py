"""标准接入的配置登记与能力登记测试。"""

from pathlib import Path
from types import SimpleNamespace

from app.adapters.standard_api_client import StandardApiError
from app.adapters.standard_api_config import (
    STANDARD_ACTIONS,
    build_standard_client,
    get_standard_device_spec,
    unregister_standard_device,
)
from app.core.config import get_settings
from app.device_integrations import _load_integration_config
from app.devices import load_builtin_devices
from app.devices.registry import (
    get_capability,
    get_device,
    unregister_capability,
    unregister_device,
)
from app.services.device_service import DeviceService

DEVICE_ID = "通用-演示实验室-示例光谱仪-01"


class RecordingRequester:
    """记录调用参数的请求函数，返回空包络。"""

    def __init__(self) -> None:
        """初始化调用记录。"""
        self.calls: list[dict] = []

    def __call__(self, **kwargs) -> SimpleNamespace:
        """记录参数后返回一个 200 的空包络。"""
        self.calls.append(kwargs)
        return SimpleNamespace(
            status_code=200,
            json=lambda: {"code": 0, "message": "ok", "data": {}},
        )


VENDOR = "demo"

DEVICE_YAML = """\
device_type: DemoSpectrometer
category: 光谱仪
adapter_type: standard_api
vendor: demo

instances:
  通用-演示实验室-示例光谱仪-01:
    name: 示例光谱仪-01
    location: A-101
    enabled: true
    auth_type: api_key
    timeout_seconds: 12
    endpoints:
      base_url: http://127.0.0.1:8021
      auth_token_env: DEMO_DEVICE_TOKEN
"""


def _load(tmp_path: Path, content: str = DEVICE_YAML, directory: str = "demo_spectrometer") -> None:
    """把设备定义写进临时目录并加载。"""
    integration_dir = tmp_path / directory
    integration_dir.mkdir(parents=True)
    (integration_dir / "device.yaml").write_text(content, encoding="utf-8")
    _load_integration_config(integration_dir)


def _cleanup(device_id: str = DEVICE_ID) -> None:
    """清掉本测试登记的设备、能力和配置，不影响其他测试。"""
    unregister_device(device_id)
    for action in STANDARD_ACTIONS:
        unregister_capability(f"{VENDOR}.{action}")
    unregister_standard_device(device_id)
    get_settings().devices.items.pop(device_id, None)


def _standard_action_keys() -> list[str]:
    """该厂商全部标准能力键，顺序同 STANDARD_ACTIONS。"""
    return [f"{VENDOR}.{action}" for action in STANDARD_ACTIONS]


def test_standard_integration_registers_device_capabilities_and_client(
    tmp_path,
    monkeypatch,
) -> None:
    """加载标准设备定义后，设备、能力、配置和客户端都能拿到。"""
    monkeypatch.setenv("DEMO_DEVICE_TOKEN", "secret-token")
    try:
        _load(tmp_path)

        device = get_device(DEVICE_ID)
        assert device is not None
        assert device.adapter_type == "standard_api"
        assert device.device_type == "DemoSpectrometer"
        assert device.name == "示例光谱仪-01"

        capability = get_capability("demo.task_create")
        assert capability is not None
        assert capability.device_category == "光谱仪"
        assert "task_type" in capability.parameter_schema.get("required", [])
        assert get_capability("demo.device_status") is not None

        spec = get_standard_device_spec(DEVICE_ID)
        assert spec is not None
        assert spec.vendor == VENDOR
        assert spec.auth_type == "api_key"
        assert spec.timeout_seconds == 12.0

        client = build_standard_client(DEVICE_ID)
        assert client.config.base_url == "http://127.0.0.1:8021"
        assert client.config.token == "secret-token"
        assert client.config.auth_type == "api_key"
        assert client.config.timeout_seconds == 12.0
    finally:
        _cleanup()


def test_standard_client_url_is_not_duplicated_when_base_url_has_prefix(
    tmp_path,
    monkeypatch,
) -> None:
    """真实地址放在实例配置里且已带 /api/v1 时，不会拼出两段前缀。"""
    monkeypatch.setenv("DEMO_DEVICE_TOKEN", "secret-token")
    requester = RecordingRequester()
    try:
        _load(tmp_path)
        get_settings().devices.items[DEVICE_ID].endpoints["base_url"] = (
            "http://device.local/api/v1"
        )

        build_standard_client(DEVICE_ID, requester=requester).get_device_info()

        assert requester.calls[0]["url"] == "http://device.local/api/v1/device/info"
    finally:
        _cleanup()


def test_missing_token_env_yields_empty_token(tmp_path, monkeypatch) -> None:
    """环境变量没有配置时令牌为空，由设备侧拒绝。"""
    monkeypatch.delenv("DEMO_DEVICE_TOKEN", raising=False)
    try:
        _load(tmp_path)

        client = build_standard_client(DEVICE_ID)

        assert client.config.token == ""
    finally:
        _cleanup()


def test_build_client_rejects_non_standard_device() -> None:
    """不是标准接口设备的，不给构造客户端。"""
    from app.devices.registry import register_device, unregister_device
    from app.domain.device import DeviceResource

    register_device(
        DeviceResource(
            device_id="non-std-config-demo",
            name="非标准设备",
            category="测试",
            adapter_type="local",
        )
    )
    try:
        build_standard_client("non-std-config-demo")
    except StandardApiError as exc:
        assert "不是标准接口设备" in exc.message
    else:
        raise AssertionError("应当抛出 StandardApiError")
    finally:
        unregister_device("non-std-config-demo")


def test_build_client_requires_base_url(tmp_path) -> None:
    """没有配接口地址时给出明确的原因。"""
    try:
        _load(tmp_path)
        get_settings().devices.items[DEVICE_ID].endpoints.pop("base_url", None)

        build_standard_client(DEVICE_ID)
    except StandardApiError as exc:
        assert "base_url" in exc.message
    finally:
        _cleanup()


def test_builtin_registry_counts_are_untouched_by_template_directory() -> None:
    """仓库里的标准设备模板目录以下划线开头，不会被自动加载。"""
    from app.device_integrations import _iter_integration_dirs

    names = [path.name for path in _iter_integration_dirs()]

    assert "_standard_api_template" not in names


def test_devices_of_same_vendor_each_keep_all_actions(tmp_path) -> None:
    """同一厂商的两份定义分类不同时，两台设备的能力目录都不会变空。"""
    washer_id = DEVICE_ID.replace("光谱仪", "清洗机")
    try:
        _load(tmp_path / "spectrometer")
        _load(
            tmp_path / "washer",
            DEVICE_YAML.replace("光谱仪", "清洗机"),
            directory="demo_washer",
        )

        keys = [
            capability.capability_key
            for capability in DeviceService().list_actions(DEVICE_ID)
        ]
        washer_keys = [
            capability.capability_key
            for capability in DeviceService().list_actions(washer_id)
        ]

        assert keys == _standard_action_keys()
        assert washer_keys == _standard_action_keys()
    finally:
        _cleanup()
        _cleanup(washer_id)


def test_instance_category_override_keeps_standard_actions(tmp_path) -> None:
    """实例上覆盖分类后，设备仍然拿得到该厂商的标准能力。"""
    overridden = DEVICE_YAML.replace("    location: A-101", "    location: A-101\n    category: 演示实验室光谱仪")
    try:
        _load(tmp_path, overridden)

        keys = [
            capability.capability_key
            for capability in DeviceService().list_actions(DEVICE_ID)
        ]

        assert keys == _standard_action_keys()
    finally:
        _cleanup()


def test_standard_device_in_legacy_category_lists_only_standard_actions(tmp_path) -> None:
    """标准设备的分类与历史设备重名时，目录里只有它自己的标准能力。"""
    load_builtin_devices()
    try:
        _load(tmp_path, DEVICE_YAML.replace("category: 光谱仪", "category: 拉曼光谱仪"))

        keys = [
            capability.capability_key
            for capability in DeviceService().list_actions(DEVICE_ID)
        ]

        assert keys == _standard_action_keys()
    finally:
        _cleanup()


def test_build_client_strips_token_whitespace(tmp_path, monkeypatch) -> None:
    """从环境变量读取令牌时去掉首尾空白，避免拼接鉴权头后 401。"""
    monkeypatch.setenv("DEMO_DEVICE_TOKEN", "  secret-token \n")
    try:
        _load(tmp_path)

        client = build_standard_client(DEVICE_ID)

        assert client.config.token == "secret-token"
    finally:
        _cleanup()

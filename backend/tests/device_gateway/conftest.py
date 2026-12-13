"""设备网关框架测试夹具。"""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from tests.device_gateway.support import build_app


@pytest.fixture
def gateway(tmp_path):
    """提供装配好的设备路由测试应用、测试客户端与设备实例。"""
    app = build_app(tmp_path)
    client = TestClient(app)
    loaded = app.state.loaded_devices[0]
    bundle = SimpleNamespace(
        app=app,
        client=client,
        device=loaded.device,
        manager=app.state.manager,
    )
    yield bundle
    app.state.manager.shutdown(wait_seconds=0)
    app.state.store.close()

"""框架测试的公共夹具。"""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from tests.support import build_app


@pytest.fixture
def gateway(tmp_path):
    """提供装配好的网关应用、测试客户端，以及应用里唯一的那台设备。"""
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

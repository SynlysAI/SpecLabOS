"""测试夹具定义。"""

import mongomock
import pytest
from minio.error import S3Error

from app.api.routes import devices, smartaccess, workflows
from app.core.config import get_settings
from app.repositories.data_asset_repository import DataAssetRepository
from app.repositories.smartaccess_image_repository import (
    SmartAccessImageRepository,
)
from app.repositories.smartaccess_repository import SmartAccessRepository
from app.repositories.smartaccess_node_repository import SmartAccessNodeRepository
from app.services.smartaccess_image_service import SmartAccessImageService
from app.services.smartaccess_node_service import SmartAccessNodeService
from app.services.smartaccess_service import SmartAccessService


@pytest.fixture(autouse=True)
def _disable_auth_by_default(monkeypatch):
    """默认关闭鉴权与本机的内置设备网关、工站群配置自动加载，避免测试受登录依赖和本机配置影响。

    需要鉴权的测试可自行 monkeypatch.setattr(get_settings().auth, "enabled", True)；
    需要内置设备网关的测试显式调用 EmbeddedDeviceGateway.load(...) 加载临时配置；
    需要工站群的测试用 StationGroupRegistry.replace(...) 注入配置。
    """
    monkeypatch.setattr(get_settings().auth, "enabled", False)
    monkeypatch.setenv("DEVICE_GATEWAY_AUTO_LOAD", "0")
    monkeypatch.setenv("STATION_GROUPS_AUTO_LOAD", "0")


@pytest.fixture
def fake_database():
    """提供基于 mongomock 的 Mongo 数据库实例。"""
    client = mongomock.MongoClient()
    return client["spec_labos_test"]


class FakeSmartAccessPublisher:
    """记录 SmartAccess 发布消息的测试发布器。"""

    def __init__(self) -> None:
        """初始化消息列表。"""
        self.messages = []

    def publish_run_requested(self, payload: dict) -> None:
        """记录运行请求发布消息。

        Args:
            payload: SmartAccess 运行请求消息。
        """
        self.messages.append(payload)


@pytest.fixture
def fake_smartaccess_service(fake_database, monkeypatch):
    """为路由测试提供隔离的 SmartAccess 服务。

    Args:
        fake_database: mongomock 测试数据库。
        monkeypatch: pytest monkeypatch 夹具。

    Returns:
        使用 fake publisher 的 SmartAccess 服务实例。
    """
    service = SmartAccessService(
        repository=SmartAccessRepository(fake_database),
        publisher=FakeSmartAccessPublisher(),
        data_repository=DataAssetRepository(fake_database),
    )
    monkeypatch.setattr(smartaccess, "get_smartaccess_service", lambda: service)
    monkeypatch.setattr(workflows, "get_smartaccess_service", lambda: service)
    return service


@pytest.fixture
def fake_smartaccess_node_service(fake_database, monkeypatch):
    """为路由测试提供隔离的 SmartAccess 节点服务。"""

    service = SmartAccessNodeService(SmartAccessNodeRepository(fake_database))
    monkeypatch.setattr(smartaccess, "get_smartaccess_node_service", lambda: service)
    return service


class _FakeObjectResponse:
    """内存版 get_object 响应。"""

    def __init__(self, content: bytes) -> None:
        """初始化响应。

        Args:
            content: 对象字节内容。
        """
        self._content = content

    def read(self) -> bytes:
        """返回对象全部字节。"""
        return self._content

    def close(self) -> None:
        """关闭响应。"""

    def release_conn(self) -> None:
        """释放连接。"""


class FakeMinioClient:
    """内存版 MinIO 客户端，按 (bucket, key) 记录对象。"""

    def __init__(self) -> None:
        """初始化空的 bucket 与对象表。"""
        self.buckets: set[str] = set()
        self.objects: dict[tuple[str, str], tuple[bytes, str]] = {}

    def bucket_exists(self, bucket_name: str) -> bool:
        """判断 bucket 是否存在。

        Args:
            bucket_name: bucket 名称。

        Returns:
            bucket 存在时为 True。
        """
        return bucket_name in self.buckets

    def make_bucket(self, bucket_name: str) -> None:
        """创建 bucket。

        Args:
            bucket_name: bucket 名称。
        """
        self.buckets.add(bucket_name)

    def put_object(
        self,
        bucket_name: str,
        object_name: str,
        data,
        length: int = -1,
        content_type: str = "application/octet-stream",
        **kwargs,
    ) -> None:
        """写入一个对象。

        Args:
            bucket_name: bucket 名称。
            object_name: 对象键。
            data: 含字节的文件对象。
            length: 对象长度。
            content_type: 对象 MIME 类型。
        """
        self.buckets.add(bucket_name)
        self.objects[(bucket_name, object_name)] = (data.read(), content_type)

    def get_object(self, bucket_name: str, object_name: str) -> _FakeObjectResponse:
        """读取一个对象。

        Args:
            bucket_name: bucket 名称。
            object_name: 对象键。

        Returns:
            对象响应。

        Raises:
            S3Error: 对象不存在时抛出 NoSuchKey。
        """
        key = (bucket_name, object_name)
        if key not in self.objects:
            raise S3Error(
                code="NoSuchKey",
                message="The specified key does not exist.",
                resource=object_name,
                request_id="",
                host_id="",
                response=None,
            )
        content, _ = self.objects[key]
        return _FakeObjectResponse(content)

    def remove_object(self, bucket_name: str, object_name: str) -> None:
        """删除一个对象，不存在时静默忽略。

        Args:
            bucket_name: bucket 名称。
            object_name: 对象键。
        """
        self.objects.pop((bucket_name, object_name), None)


@pytest.fixture
def fake_minio() -> FakeMinioClient:
    """提供内存版 MinIO 客户端。"""
    return FakeMinioClient()


@pytest.fixture
def fake_smartaccess_image_service(fake_database, fake_minio, monkeypatch):
    """为路由测试提供隔离的 SmartAccess 图片服务（内存 Mongo + 内存 MinIO）。

    同时替换 SmartAccess 集成接口与设备图片静态接口两个入口拿到的服务。

    Args:
        fake_database: mongomock 测试数据库。
        fake_minio: 内存版 MinIO 客户端。
        monkeypatch: pytest monkeypatch 夹具。

    Returns:
        SmartAccess 图片服务实例。
    """
    service = SmartAccessImageService(
        SmartAccessImageRepository(fake_database),
        minio_client=fake_minio,
    )
    monkeypatch.setattr(smartaccess, "get_smartaccess_image_service", lambda: service)
    monkeypatch.setattr(devices, "get_smartaccess_image_service", lambda: service)
    return service

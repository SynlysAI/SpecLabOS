"""SmartAccess 设备图片服务测试。"""

import pytest
from fastapi import HTTPException

from app.core.config import get_settings
from app.domain.device import DeviceResource
from app.repositories.smartaccess_image_repository import (
    SmartAccessImageRepository,
)
from app.services.device_service import DeviceService
from app.services.smartaccess_device_service import SmartAccessDeviceService
from app.services.smartaccess_image_service import SmartAccessImageService


class FakeTemplateService:
    """提供固定已发布模板的测试服务。"""

    @staticmethod
    def list_templates(status: str | None = None) -> list[dict]:
        """返回一条已发布模板。

        Args:
            status: 模板状态过滤条件。

        Returns:
            模板记录列表。
        """
        return [
            {
                "template_id": "tpl_ccswitch",
                "template_version": "1.0.0",
                "source_device_id": "pc-workstation",
                "anchor_profile": "CCswitch软件",
                "status": "published",
                "step_count": 2,
            }
        ]

    @staticmethod
    def list_runs() -> list[dict]:
        """返回空运行列表。

        Returns:
            运行记录列表。
        """
        return []


class FakeImageService:
    """提供固定设备图片地址的测试服务。"""

    @staticmethod
    def list_image_urls() -> dict[str, str]:
        """返回执行端到图片地址的映射。

        Returns:
            图片地址映射。
        """
        return {
            "pc-workstation": (
                "/api/device-images/smartaccess-device-abc123?v=deadbeef"
            )
        }


def _build_service(fake_database, minio_client) -> SmartAccessImageService:
    """构造使用给定对象存储客户端的图片服务。

    Args:
        fake_database: mongomock 测试数据库。
        minio_client: MinIO 客户端。

    Returns:
        图片服务实例。
    """
    return SmartAccessImageService(
        SmartAccessImageRepository(fake_database),
        minio_client=minio_client,
    )


def test_save_image_stores_object_and_returns_url(fake_database, fake_minio) -> None:
    """验证设备图片写入对象存储并生成带版本号的访问地址。"""
    service = _build_service(fake_database, fake_minio)

    record = service.save_image(
        "pc-workstation",
        "device.png",
        "image/png",
        b"fake-png-content",
    )

    assert record["source_device_id"] == "pc-workstation"
    stored = fake_minio.objects[
        ("speclabos-data", f"smartaccess/device-images/{record['storage_name']}")
    ]
    assert stored == (b"fake-png-content", "image/png")
    assert record["image_url"].startswith(
        "/api/device-images/smartaccess-device-"
    )
    assert "?v=" in record["image_url"]
    assert service.get_image_url("pc-workstation") == record["image_url"]
    assert service.list_image_urls() == {"pc-workstation": record["image_url"]}
    stem = record["storage_name"].removesuffix(".png")
    assert service.read_image(stem) == (b"fake-png-content", "image/png")


def test_save_image_replaces_previous_object_with_other_extension(
    fake_database,
    fake_minio,
) -> None:
    """验证更换图片格式后旧对象被清理。"""
    service = _build_service(fake_database, fake_minio)

    first = service.save_image("pc-workstation", "device.png", "image/png", b"png")
    second = service.save_image("pc-workstation", "device.webp", "image/webp", b"webp")

    keys = [key for _, key in fake_minio.objects]
    assert len(keys) == 1
    assert keys[0].endswith(second["storage_name"])
    assert second["storage_name"].endswith(".webp")
    assert first["storage_name"].endswith(".png")


def test_save_image_rejects_unsupported_format(fake_database, fake_minio) -> None:
    """验证不支持的图片格式会被拒绝。"""
    service = _build_service(fake_database, fake_minio)

    with pytest.raises(HTTPException) as exc_info:
        service.save_image("pc-workstation", "device.txt", "text/plain", b"text")

    assert getattr(exc_info.value, "status_code", None) == 400
    assert not fake_minio.objects


def test_save_view_image_stores_object_and_lists_urls(
    fake_database,
    fake_minio,
) -> None:
    """验证视图截图按设备与视图写入对象存储，并能按视图列出访问地址。"""
    service = _build_service(fake_database, fake_minio)

    main = service.save_view_image(
        "dev-1",
        "main",
        "capture.png",
        "image/png",
        b"main-capture",
        anchors_revision="sha256:abc",
    )
    settings = service.save_view_image(
        "dev-1",
        "settings",
        "capture.png",
        "image/png",
        b"settings-capture",
        anchors_revision="sha256:abc",
    )

    assert main["image_url"].startswith("/api/device-images/smartaccess-view-")
    assert main["image_url"] != settings["image_url"]
    assert main["anchors_revision"] == "sha256:abc"
    assert service.list_view_image_urls("dev-1") == {
        "main": main["image_url"],
        "settings": settings["image_url"],
    }
    assert service.list_view_image_urls("dev-other") == {}
    assert set(service.list_all_view_image_urls()) == {"dev-1"}
    stem = main["image_url"].split("/api/device-images/")[1].split("?")[0]
    assert service.read_image(stem) == (b"main-capture", "image/png")
    # 截图键放在独立前缀下，不与设备展示图混在一起
    keys = sorted(key for _, key in fake_minio.objects)
    assert all(key.startswith("smartaccess/view-images/") for key in keys)


def test_prune_view_images_removes_stale_objects(fake_database, fake_minio) -> None:
    """验证重新发布后，已不在锚点配置里的视图截图会被清理。"""
    service = _build_service(fake_database, fake_minio)
    for view_id in ("main", "settings"):
        service.save_view_image(
            "dev-1",
            view_id,
            "capture.png",
            "image/png",
            view_id.encode(),
        )

    removed = service.prune_view_images("dev-1", ["main"])

    assert removed == 1
    assert list(service.list_view_image_urls("dev-1")) == ["main"]
    assert len(fake_minio.objects) == 1


def test_read_image_falls_back_to_legacy_local_file(
    fake_database,
    fake_minio,
    tmp_path,
    monkeypatch,
) -> None:
    """验证升级前只存在本地目录的旧图片仍能读出。"""
    monkeypatch.setattr(get_settings().device_images, "image_dir", str(tmp_path))
    repository = SmartAccessImageRepository(fake_database)
    # 旧版本写入的记录没有 storage_key，文件落在本地图片目录
    repository.upsert_image(
        "pc-workstation",
        "smartaccess-device-legacy.png",
        "image/png",
        "deadbeef",
    )
    (tmp_path / "smartaccess-device-legacy.png").write_bytes(b"legacy")

    content = _build_service(fake_database, fake_minio).read_image(
        "smartaccess-device-legacy"
    )

    assert content == (b"legacy", "image/png")


def test_read_image_returns_none_for_unknown_stem(fake_database, fake_minio) -> None:
    """验证查不到记录时返回 None。"""
    service = _build_service(fake_database, fake_minio)

    assert service.read_image("smartaccess-device-missing") is None


def test_smartaccess_device_carries_uploaded_image_url() -> None:
    """验证虚拟设备会带上执行端设备图片地址。"""
    service = SmartAccessDeviceService(
        smartaccess_service=FakeTemplateService(),
        image_service=FakeImageService(),
    )

    devices = service.list_devices()

    assert len(devices) == 1
    assert devices[0].device_id == "smartaccess:pc-workstation"
    assert devices[0].image_url == (
        "/api/device-images/smartaccess-device-abc123?v=deadbeef"
    )


def test_serialize_device_prefers_resource_image_url() -> None:
    """验证设备序列化优先使用资源自带的图片地址。"""
    device = DeviceResource(
        device_id="smartaccess:pc-workstation",
        name="CCswitch软件",
        category="SmartAccess 远程设备",
        device_type="SmartAccessDevice",
        image_url="/api/device-images/smartaccess-device-abc123?v=deadbeef",
    )

    serialized = DeviceService.serialize_device(device)

    assert serialized["image_url"] == (
        "/api/device-images/smartaccess-device-abc123?v=deadbeef"
    )

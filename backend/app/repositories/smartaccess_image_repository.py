"""SmartAccess 执行端图片 MongoDB 仓储：设备展示图与视图截图。"""

import re
from datetime import datetime, timezone


def _now_text() -> str:
    """返回当前 UTC ISO 时间文本。

    Returns:
        当前时间文本。
    """
    return datetime.now(timezone.utc).isoformat()


class SmartAccessImageRepository:
    """SmartAccess 设备展示图与视图截图仓储。"""

    def __init__(self, database) -> None:
        """初始化仓储。

        Args:
            database: MongoDB 数据库实例。
        """
        self._images = database["smartaccess_device_images"]
        self._view_images = database["smartaccess_view_images"]
        try:
            self._view_images.create_index(
                [("device_id", 1), ("view_id", 1)],
                unique=True,
            )
        except Exception:  # noqa: BLE001 - 索引已存在或 Mongo 不可用时忽略
            pass

    def upsert_image(
        self,
        source_device_id: str,
        storage_name: str,
        content_type: str,
        sha256: str,
        *,
        storage_key: str = "",
    ) -> dict:
        """保存或更新执行端设备图片记录。

        Args:
            source_device_id: 发布图片的执行端 ID。
            storage_name: 图片文件存储名。
            content_type: 图片 MIME 类型。
            sha256: 图片内容哈希。
            storage_key: 对象存储里的键；为空时沿用旧版本地目录的存放方式。

        Returns:
            图片记录。
        """
        now = _now_text()
        record = {
            "source_device_id": source_device_id,
            "storage_name": storage_name,
            "content_type": content_type,
            "sha256": sha256,
            "updated_at": now,
        }
        if storage_key:
            record["storage_key"] = storage_key
        self._images.update_one(
            {"source_device_id": source_device_id},
            {"$set": record},
            upsert=True,
        )
        return dict(record)

    def get_image(self, source_device_id: str) -> dict | None:
        """读取指定执行端的设备图片记录。

        Args:
            source_device_id: 执行端 ID。

        Returns:
            图片记录，不存在时返回 None。
        """
        return self._images.find_one({"source_device_id": source_device_id})

    def list_images(self) -> list[dict]:
        """列出全部执行端设备图片记录。

        Returns:
            图片记录列表。
        """
        return list(self._images.find({}))

    def find_by_storage_stem(self, stem: str) -> dict | None:
        """按存储名（不含扩展名）查找设备展示图或视图截图记录。

        供 ``/api/device-images/{stem}`` 直出图片时反查对象存储键。

        Args:
            stem: 存储名去掉扩展名后的部分。

        Returns:
            图片记录，不存在时返回 None。
        """
        if not stem:
            return None
        pattern = f"^{re.escape(stem)}\\.[a-z0-9]+$"
        for collection in (self._images, self._view_images):
            record = collection.find_one({"storage_name": {"$regex": pattern}})
            if record:
                return record
        return None

    def upsert_view_image(
        self,
        device_id: str,
        view_id: str,
        storage_name: str,
        content_type: str,
        sha256: str,
        *,
        storage_key: str = "",
        anchors_revision: str = "",
    ) -> dict:
        """保存或更新设备某个视图的截图记录。

        Args:
            device_id: 仪器设备 ID。
            view_id: 视图 ID。
            storage_name: 截图文件存储名。
            content_type: 截图 MIME 类型。
            sha256: 截图内容哈希。
            storage_key: 对象存储里的键。
            anchors_revision: 截图对应的锚点配置版本号。

        Returns:
            视图截图记录。
        """
        record = {
            "device_id": device_id,
            "view_id": view_id,
            "storage_name": storage_name,
            "content_type": content_type,
            "sha256": sha256,
            "anchors_revision": anchors_revision,
            "updated_at": _now_text(),
        }
        if storage_key:
            record["storage_key"] = storage_key
        self._view_images.update_one(
            {"device_id": device_id, "view_id": view_id},
            {"$set": record},
            upsert=True,
        )
        return dict(record)

    def get_view_image(self, device_id: str, view_id: str) -> dict | None:
        """读取设备某个视图的截图记录。

        Args:
            device_id: 仪器设备 ID。
            view_id: 视图 ID。

        Returns:
            截图记录，不存在时返回 None。
        """
        return self._view_images.find_one(
            {"device_id": device_id, "view_id": view_id}
        )

    def list_view_images(self, device_id: str) -> list[dict]:
        """列出设备全部视图的截图记录。

        Args:
            device_id: 仪器设备 ID。

        Returns:
            截图记录列表。
        """
        return list(self._view_images.find({"device_id": device_id}))

    def list_all_view_images(self) -> list[dict]:
        """列出全部设备的视图截图记录。

        Returns:
            截图记录列表。
        """
        return list(self._view_images.find({}))

    def delete_view_images_not_in(
        self,
        device_id: str,
        keep_view_ids: list[str],
    ) -> list[dict]:
        """删除设备下不在保留列表内的视图截图记录。

        Args:
            device_id: 仪器设备 ID。
            keep_view_ids: 需要保留的视图 ID。

        Returns:
            被删除的截图记录列表，供调用方清理对象存储。
        """
        stale = list(
            self._view_images.find(
                {"device_id": device_id, "view_id": {"$nin": keep_view_ids}}
            )
        )
        if not stale:
            return []
        self._view_images.delete_many({"_id": {"$in": [item["_id"] for item in stale]}})
        return stale

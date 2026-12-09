"""SmartAccess 执行端图片业务服务：设备展示图与视图截图。"""

import hashlib
import logging
from io import BytesIO
from pathlib import Path

from fastapi import HTTPException
from minio.error import S3Error

from app.core.config import get_settings
from app.core.minio_storage import get_minio_bucket, get_minio_client
from app.repositories.smartaccess_image_repository import SmartAccessImageRepository

logger = logging.getLogger(__name__)

SUPPORTED_IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".gif")
MAX_IMAGE_BYTES = 5 * 1024 * 1024
# 视图截图是整个窗口的校准截图，高分辨率屏上比展示图大，单独放宽上限
MAX_VIEW_IMAGE_BYTES = 10 * 1024 * 1024
CONTENT_TYPE_EXTENSIONS = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}
# 存储名前缀；/api/device-images/{存储名} 据此区分 SmartAccess 上传图与内置设备类型图
SMARTACCESS_IMAGE_STEM_PREFIX = "smartaccess-"
DEVICE_IMAGE_STEM_PREFIX = "smartaccess-device-"
VIEW_IMAGE_STEM_PREFIX = "smartaccess-view-"
# 与 SmartDataHub 数据文件共用 bucket，但放在独立前缀下，不登记为数据资产
DEVICE_IMAGE_KEY_PREFIX = "smartaccess/device-images"
VIEW_IMAGE_KEY_PREFIX = "smartaccess/view-images"


class SmartAccessImageService:
    """管理执行端上传的设备展示图与视图截图，文件存 MinIO、记录存 MongoDB。"""

    def __init__(
        self,
        repository: SmartAccessImageRepository,
        minio_client=None,
    ) -> None:
        """初始化服务。

        Args:
            repository: 设备图片仓储。
            minio_client: MinIO 客户端，默认使用全局客户端。
        """
        self._repository = repository
        self._minio_client = minio_client or get_minio_client()

    def save_image(
        self,
        source_device_id: str,
        filename: str,
        content_type: str,
        content: bytes,
    ) -> dict:
        """保存执行端上传的设备展示图。

        Args:
            source_device_id: 上传图片的设备 ID。
            filename: 原始文件名，用于推断扩展名。
            content_type: 图片 MIME 类型。
            content: 图片二进制内容。

        Returns:
            含图片访问地址的记录。

        Raises:
            HTTPException: 参数不合法或对象存储写入失败时抛出。
        """
        device_id = (source_device_id or "").strip()
        if not device_id:
            raise HTTPException(status_code=400, detail="source_device_id 不能为空")
        if not content:
            raise HTTPException(status_code=400, detail="图片内容不能为空")
        if len(content) > MAX_IMAGE_BYTES:
            raise HTTPException(status_code=413, detail="图片大小不能超过 5MB")

        extension = self._resolve_extension(filename, content_type)
        mime_type = content_type or self._extension_content_type(extension)
        digest = hashlib.sha256(content).hexdigest()
        device_hash = self._short_hash(device_id)
        storage_name = f"{DEVICE_IMAGE_STEM_PREFIX}{device_hash}{extension}"
        storage_key = f"{DEVICE_IMAGE_KEY_PREFIX}/{storage_name}"

        previous = self._repository.get_image(device_id)
        self._put_object(storage_key, content, mime_type)
        record = self._repository.upsert_image(
            device_id,
            storage_name,
            mime_type,
            digest,
            storage_key=storage_key,
        )
        self._discard_previous(previous, storage_key)
        record["image_url"] = self._build_image_url(storage_name, digest)
        return record

    def save_view_image(
        self,
        device_id: str,
        view_id: str,
        filename: str,
        content_type: str,
        content: bytes,
        *,
        anchors_revision: str = "",
    ) -> dict:
        """保存执行端上传的视图校准截图。

        截图与锚点区域共用同一参考系，平台画布据此叠加显示锚点位置。

        Args:
            device_id: 仪器设备 ID。
            view_id: 视图 ID。
            filename: 原始文件名，用于推断扩展名。
            content_type: 截图 MIME 类型。
            content: 截图二进制内容。
            anchors_revision: 截图对应的锚点配置版本号。

        Returns:
            含截图访问地址的记录。

        Raises:
            HTTPException: 参数不合法或对象存储写入失败时抛出。
        """
        device_id = (device_id or "").strip()
        view_id = (view_id or "").strip()
        if not device_id:
            raise HTTPException(status_code=400, detail="device_id 不能为空")
        if not view_id:
            raise HTTPException(status_code=400, detail="view_id 不能为空")
        if not content:
            raise HTTPException(status_code=400, detail="截图内容不能为空")
        if len(content) > MAX_VIEW_IMAGE_BYTES:
            raise HTTPException(status_code=413, detail="截图大小不能超过 10MB")

        extension = self._resolve_extension(filename, content_type)
        mime_type = content_type or self._extension_content_type(extension)
        digest = hashlib.sha256(content).hexdigest()
        device_hash = self._short_hash(device_id)
        view_hash = self._short_hash(view_id)
        storage_name = (
            f"{VIEW_IMAGE_STEM_PREFIX}{device_hash}-{view_hash}{extension}"
        )
        storage_key = f"{VIEW_IMAGE_KEY_PREFIX}/{device_hash}/{view_hash}{extension}"

        previous = self._repository.get_view_image(device_id, view_id)
        self._put_object(storage_key, content, mime_type)
        record = self._repository.upsert_view_image(
            device_id,
            view_id,
            storage_name,
            mime_type,
            digest,
            storage_key=storage_key,
            anchors_revision=anchors_revision,
        )
        self._discard_previous(previous, storage_key)
        record["image_url"] = self._build_image_url(storage_name, digest)
        return record

    def get_image_url(self, source_device_id: str) -> str:
        """读取执行端设备图片访问地址。

        Args:
            source_device_id: 设备 ID。

        Returns:
            图片访问地址；未上传时返回空字符串。
        """
        record = self._repository.get_image(source_device_id)
        if not record:
            return ""
        return self._build_image_url(
            str(record.get("storage_name") or ""),
            str(record.get("sha256") or ""),
        )

    def list_image_urls(self) -> dict[str, str]:
        """列出全部执行端设备图片访问地址。

        Returns:
            设备 ID 到图片访问地址的映射。
        """
        urls: dict[str, str] = {}
        for record in self._repository.list_images():
            device_id = str(record.get("source_device_id") or "")
            if not device_id:
                continue
            urls[device_id] = self._build_image_url(
                str(record.get("storage_name") or ""),
                str(record.get("sha256") or ""),
            )
        return urls

    def list_view_image_urls(self, device_id: str) -> dict[str, str]:
        """列出一台设备全部视图的截图访问地址。

        Args:
            device_id: 仪器设备 ID。

        Returns:
            视图 ID 到截图访问地址的映射。
        """
        return self._group_view_image_urls(
            self._repository.list_view_images(device_id)
        ).get(device_id, {})

    def list_all_view_image_urls(self) -> dict[str, dict[str, str]]:
        """列出全部设备各视图的截图访问地址。

        Returns:
            设备 ID 到「视图 ID → 截图访问地址」映射的映射。
        """
        return self._group_view_image_urls(self._repository.list_all_view_images())

    def prune_view_images(self, device_id: str, keep_view_ids: list[str]) -> int:
        """清理设备下已不在锚点配置里的视图截图。

        Args:
            device_id: 仪器设备 ID。
            keep_view_ids: 当前锚点配置里仍存在的视图 ID。

        Returns:
            清理掉的截图数量。
        """
        removed = self._repository.delete_view_images_not_in(device_id, keep_view_ids)
        for record in removed:
            self._discard_previous(record, "")
        return len(removed)

    def read_image(self, storage_stem: str) -> tuple[bytes, str] | None:
        """按存储名读取图片内容，供 ``/api/device-images/{stem}`` 直出。

        Args:
            storage_stem: 存储名去掉扩展名后的部分。

        Returns:
            (图片字节, MIME 类型)；图片不存在时返回 None。

        Raises:
            HTTPException: 对象存储不可达时抛出。
        """
        record = self._repository.find_by_storage_stem(storage_stem)
        if not record:
            return None
        content_type = str(record.get("content_type") or "application/octet-stream")
        storage_key = str(record.get("storage_key") or "")
        if storage_key:
            try:
                response = self._minio_client.get_object(get_minio_bucket(), storage_key)
            except S3Error as exc:
                # 对象不存在时继续回退本地旧文件；其他错误（存储不可达等）直接报出
                if exc.code != "NoSuchKey":
                    raise HTTPException(
                        status_code=502,
                        detail=f"读取图片失败: {exc}",
                    ) from exc
            else:
                try:
                    return response.read(), content_type
                finally:
                    response.close()
                    response.release_conn()
        legacy_path = self._legacy_image_path(str(record.get("storage_name") or ""))
        if legacy_path is None:
            return None
        return legacy_path.read_bytes(), content_type

    def _put_object(self, storage_key: str, content: bytes, content_type: str) -> None:
        """把图片写入对象存储。

        Args:
            storage_key: 对象存储键。
            content: 图片字节。
            content_type: 图片 MIME 类型。

        Raises:
            HTTPException: bucket 初始化或写入失败时抛出。
        """
        bucket = get_minio_bucket()
        try:
            if not self._minio_client.bucket_exists(bucket):
                self._minio_client.make_bucket(bucket)
            self._minio_client.put_object(
                bucket,
                storage_key,
                BytesIO(content),
                length=len(content),
                content_type=content_type,
            )
        except S3Error as exc:
            raise HTTPException(status_code=502, detail=f"MinIO 上传失败: {exc}") from exc

    def _discard_previous(self, record: dict | None, current_key: str) -> None:
        """清理被替换掉的旧图片：对象存储里的旧对象与升级前的本地旧文件。

        Args:
            record: 旧图片记录，可为 None。
            current_key: 当前仍在使用的对象存储键；与旧键相同时不删对象。
        """
        if not record:
            return
        old_key = str(record.get("storage_key") or "")
        if old_key and old_key != current_key:
            try:
                self._minio_client.remove_object(get_minio_bucket(), old_key)
            except S3Error as exc:
                logger.warning("删除 MinIO 旧图片失败: key=%s error=%s", old_key, exc)
        legacy_path = self._legacy_image_path(str(record.get("storage_name") or ""))
        if legacy_path is not None:
            legacy_path.unlink(missing_ok=True)

    def _group_view_image_urls(self, records: list[dict]) -> dict[str, dict[str, str]]:
        """把视图截图记录按设备分组为访问地址映射。

        Args:
            records: 视图截图记录列表。

        Returns:
            设备 ID 到「视图 ID → 截图访问地址」映射的映射。
        """
        grouped: dict[str, dict[str, str]] = {}
        for record in records:
            device_id = str(record.get("device_id") or "")
            view_id = str(record.get("view_id") or "")
            if not device_id or not view_id:
                continue
            grouped.setdefault(device_id, {})[view_id] = self._build_image_url(
                str(record.get("storage_name") or ""),
                str(record.get("sha256") or ""),
            )
        return grouped

    @staticmethod
    def _short_hash(text: str) -> str:
        """生成用于存储名的短哈希。

        Args:
            text: 原始文本。

        Returns:
            16 位十六进制哈希。
        """
        return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]

    @staticmethod
    def _resolve_extension(filename: str, content_type: str) -> str:
        """根据文件名或 MIME 类型解析图片扩展名。

        Args:
            filename: 原始文件名。
            content_type: 图片 MIME 类型。

        Returns:
            小写扩展名。

        Raises:
            HTTPException: 不支持的图片格式时抛出。
        """
        suffix = Path(filename or "").suffix.lower()
        if suffix in SUPPORTED_IMAGE_EXTENSIONS:
            return suffix
        mapped = CONTENT_TYPE_EXTENSIONS.get((content_type or "").lower())
        if mapped:
            return mapped
        raise HTTPException(status_code=400, detail="仅支持 jpg/png/webp/gif 图片")

    @staticmethod
    def _extension_content_type(extension: str) -> str:
        """根据扩展名返回图片 MIME 类型。

        Args:
            extension: 图片扩展名。

        Returns:
            图片 MIME 类型。
        """
        for content_type, mapped in CONTENT_TYPE_EXTENSIONS.items():
            if mapped == extension:
                return content_type
        return "application/octet-stream"

    @staticmethod
    def _legacy_image_path(storage_name: str) -> Path | None:
        """解析升级前存放在本地图片目录的旧文件路径。

        Args:
            storage_name: 图片文件存储名。

        Returns:
            本地文件路径；目录未配置或文件不存在时返回 None。
        """
        image_dir = (get_settings().device_images.image_dir or "").strip()
        if not image_dir or not storage_name:
            return None
        path = Path(image_dir) / storage_name
        return path if path.is_file() else None

    @staticmethod
    def _build_image_url(storage_name: str, digest: str) -> str:
        """构造图片访问地址。

        Args:
            storage_name: 图片文件存储名。
            digest: 图片内容哈希，用于缓存失效。

        Returns:
            图片访问地址；存储名为空时返回空字符串。
        """
        if not storage_name:
            return ""
        stem = Path(storage_name).stem
        version = (digest or "")[:8]
        return f"/api/device-images/{stem}?v={version}"

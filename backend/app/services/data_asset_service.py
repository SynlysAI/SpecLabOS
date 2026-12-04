"""SmartDataHub 数据资产业务服务。"""

from __future__ import annotations

import json
import os
import re
import tempfile
import zipfile
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, UploadFile
from minio.error import S3Error

from app.core.config import get_settings
from app.core.minio_storage import get_minio_bucket, get_minio_client
from app.repositories.data_asset_repository import DataAssetRepository


class DataAssetService:
    """处理数据资产上传、归档和查询。"""

    def __init__(
        self,
        repository: DataAssetRepository | None = None,
        minio_client: Any | None = None,
    ) -> None:
        """初始化数据资产服务。

        Args:
            repository: 数据资产仓储，默认使用全局仓储。
            minio_client: MinIO 客户端，默认使用全局客户端。
        """
        self._repository = repository or DataAssetRepository()
        self._minio_client = minio_client or get_minio_client()

    def ingest_file(
        self,
        uploaded_file: UploadFile,
        metadata_text: str,
    ) -> dict[str, Any]:
        """接收单个文件并归档到 MinIO 和 MongoDB。

        Args:
            uploaded_file: 上传的文件对象。
            metadata_text: 采集器传入的元数据 JSON 字符串。

        Returns:
            文件资产落库后的结果。
        """
        metadata = self._parse_metadata(metadata_text)
        collector_id = self._require_text(metadata, "collector_id")
        device_id = self._require_text(metadata, "device_id")
        data_type = self._require_text(metadata, "data_type")
        asset_kind = str(metadata.get("asset_kind") or "file")
        asset_group_id = self._require_text(metadata, "asset_group_id")
        root_name = self._require_text(metadata, "root_name")
        relative_path = self._require_text(metadata, "relative_path")
        filename = str(metadata.get("filename") or uploaded_file.filename or root_name)
        content_type = str(
            metadata.get("content_type") or uploaded_file.content_type or "application/octet-stream"
        )
        file_hash = self._require_text(metadata, "file_hash")
        file_size = self._resolve_file_size(uploaded_file)
        created_at = self._resolve_created_at(metadata)
        storage_bucket = get_minio_bucket()
        storage_key = self._build_storage_key(
            device_id=device_id,
            data_type=data_type,
            created_at=created_at,
            asset_kind=asset_kind,
            root_name=root_name,
            relative_path=relative_path,
        )
        storage_uri = f"minio://{storage_bucket}/{storage_key}"

        self._ensure_bucket(storage_bucket)
        try:
            uploaded_file.file.seek(0)
            self._minio_client.put_object(
                storage_bucket,
                storage_key,
                uploaded_file.file,
                length=file_size,
                content_type=content_type,
            )
        except S3Error as exc:
            raise HTTPException(status_code=502, detail=f"MinIO 上传失败: {exc}") from exc

        record = self._repository.create_file_asset(
            collector_id=collector_id,
            device_id=device_id,
            data_type=data_type,
            asset_kind=asset_kind,
            asset_group_id=asset_group_id,
            root_name=root_name,
            relative_path=relative_path,
            filename=filename,
            content_type=content_type,
            file_size=file_size,
            file_hash=file_hash,
            storage_bucket=storage_bucket,
            storage_key=storage_key,
            storage_uri=storage_uri,
            metadata=metadata,
        )
        return record

    def list_assets(
        self,
        *,
        limit: int = 50,
        keyword: str | None = None,
        device_id: str | None = None,
        collector_id: str | None = None,
        data_type: str | None = None,
        asset_kind: str | None = None,
        ingested_start: datetime | None = None,
        ingested_end: datetime | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        """查询数据资产列表。

        Args:
            limit: 最大返回数量。
            keyword: 关键词，匹配资产名、文件名或资产组。
            device_id: 设备 ID。
            collector_id: 采集器 ID。
            data_type: 数据类型。
            asset_kind: 资产类型，文件或目录。
            ingested_start: 入库时间下界（含）。
            ingested_end: 入库时间上界（含）。

        Returns:
            资产记录列表和匹配总数。
        """
        return self._repository.list_assets(
            limit=limit,
            keyword=keyword,
            device_id=device_id,
            collector_id=collector_id,
            data_type=data_type,
            asset_kind=asset_kind,
            ingested_start=ingested_start,
            ingested_end=ingested_end,
        )

    def get_overview(self) -> dict[str, Any]:
        """获取 SmartDataHub 数据资产概览。

        Returns:
            数据资产全量统计和分布数据。
        """
        return self._repository.get_overview()

    def get_device_stats(self) -> dict[str, Any]:
        """获取 SmartDataHub 按设备聚合的数据统计。"""
        return self._repository.get_device_stats()


    def list_files_by_type(
        self,
        data_type: str,
        *,
        keyword: str | None = None,
        device_id: str | None = None,
        start_at: str | None = None,
        end_at: str | None = None,
        limit: int = 100,
    ) -> tuple[list[dict[str, Any]], int]:
        """按数据类型查询文件。

        Args:
            data_type: 数据类型。
            keyword: 文件名或路径关键字。
            device_id: 设备 ID。
            start_at: 入库时间下限。
            end_at: 入库时间上限。
            limit: 最大返回数量。

        Returns:
            文件记录列表和匹配总数。
        """
        return self._repository.list_files_by_type(
            data_type,
            keyword=keyword,
            device_id=device_id,
            start_at=start_at,
            end_at=end_at,
            limit=limit,
        )

    def open_file_stream(self, file_id: str) -> tuple[Any, str, str, int]:
        """打开数据文件的二进制下载流。

        Args:
            file_id: 数据文件 ID。

        Returns:
            (字节流迭代器, 文件名, MIME 类型, 文件大小)；文件不存在时抛 404。

        Raises:
            HTTPException: 文件不存在或对象存储不可达。
        """
        record = self._repository.get_file(file_id)
        if record is None:
            raise HTTPException(status_code=404, detail="数据文件不存在")
        stream = self._open_object_stream(record)
        return (
            stream,
            str(record.get("filename") or file_id),
            str(record.get("content_type") or "application/octet-stream"),
            int(record.get("file_size") or 0),
        )

    def get_file_record(self, file_id: str) -> dict[str, Any] | None:
        """按 ID 获取文件记录，供路由层判定权限。

        Args:
            file_id: 数据文件 ID。

        Returns:
            文件记录；不存在时返回 None。
        """
        return self._repository.get_file(file_id)

    def get_asset_record(self, asset_id: str) -> dict[str, Any] | None:
        """按 ID 获取资产记录，供路由层判定权限。

        Args:
            asset_id: 数据资产 ID。

        Returns:
            资产记录；不存在时返回 None。
        """
        return self._repository.get_asset(asset_id)

    def delete_file(self, file_id: str) -> dict[str, Any]:
        """删除数据文件及其 MinIO 存储对象。

        Args:
            file_id: 数据文件 ID。

        Returns:
            被删除文件的摘要信息。

        Raises:
            HTTPException: 文件不存在或存储对象删除失败。
        """
        record = self._repository.get_file(file_id)
        if record is None:
            raise HTTPException(status_code=404, detail="数据文件不存在")
        self._remove_storage_object(record)
        self._repository.delete_file(file_id)
        return {
            "file_id": file_id,
            "filename": str(record.get("filename") or ""),
            "asset_id": str(record.get("asset_id") or ""),
        }

    def delete_asset(self, asset_id: str) -> dict[str, Any]:
        """删除资产及其全部文件记录与 MinIO 存储对象。

        先清理存储对象再删除数据库记录，失败时可安全重试。

        Args:
            asset_id: 数据资产 ID。

        Returns:
            删除摘要信息。

        Raises:
            HTTPException: 存储对象删除失败，此时数据库记录保持不变。
        """
        file_docs = self._repository.list_files(asset_id, limit=2000)
        for record in file_docs:
            self._remove_storage_object(record)
        self._repository.delete_asset(asset_id)
        return {
            "asset_id": asset_id,
            "deleted_file_count": len(file_docs),
        }

    def pack_asset_to_zip(self, asset_id: str) -> str:
        """把资产下全部文件打包为 zip 临时文件。

        Args:
            asset_id: 数据资产 ID。

        Returns:
            临时压缩包路径，由调用方负责清理。

        Raises:
            HTTPException: 资产下没有文件或对象读取失败。
        """
        files = self._repository.list_files(asset_id, limit=2000)
        if not files:
            raise HTTPException(status_code=404, detail="资产下没有可下载的文件")
        fd, temp_path = tempfile.mkstemp(suffix=".zip")
        os.close(fd)
        try:
            with zipfile.ZipFile(temp_path, "w", zipfile.ZIP_DEFLATED) as archive:
                for record in files:
                    entry_name = str(
                        record.get("relative_path") or record.get("filename") or record.get("file_id")
                    )
                    self._write_zip_entry(archive, record, entry_name)
        except Exception:
            _safe_remove(temp_path)
            raise
        return temp_path

    def pack_assets_to_zip(self, asset_ids: Sequence[str]) -> str:
        """把多个资产下的全部文件打包为 zip 临时文件，每个资产占一个顶层目录。

        任一资产不存在时整体失败，避免调用方拿到缺少数据的压缩包。

        Args:
            asset_ids: 数据资产 ID 列表，重复 ID 只处理一次。

        Returns:
            临时压缩包路径，由调用方负责清理。

        Raises:
            HTTPException: 任一资产不存在、所选资产都没有文件或对象读取失败。
        """
        unique_ids = list(dict.fromkeys(asset_ids))
        records = []
        for asset_id in unique_ids:
            record = self._repository.get_asset(asset_id)
            if record is None:
                raise HTTPException(status_code=404, detail=f"数据资产不存在: {asset_id}")
            records.append(record)

        fd, temp_path = tempfile.mkstemp(suffix=".zip")
        os.close(fd)
        try:
            entry_count = 0
            with zipfile.ZipFile(temp_path, "w", zipfile.ZIP_DEFLATED) as archive:
                for dir_name, asset_id in zip(_build_asset_dir_names(records), unique_ids):
                    for file_record in self._repository.list_files(asset_id, limit=2000):
                        raw_name = str(
                            file_record.get("relative_path")
                            or file_record.get("filename")
                            or file_record.get("file_id")
                        )
                        entry_path = _to_zip_path(raw_name, str(file_record.get("file_id")))
                        self._write_zip_entry(archive, file_record, f"{dir_name}/{entry_path}")
                        entry_count += 1
            if entry_count == 0:
                raise HTTPException(status_code=404, detail="所选资产下没有可下载的文件")
        except Exception:
            _safe_remove(temp_path)
            raise
        return temp_path

    def _open_object_stream(self, record: dict[str, Any]) -> Any:
        """打开文件记录对应的 MinIO 对象字节流。

        Args:
            record: 数据文件记录。

        Returns:
            字节块迭代器。

        Raises:
            HTTPException: 记录缺少存储键或对象读取失败。
        """
        bucket_name = str(record.get("storage_bucket") or get_minio_bucket())
        storage_key = str(record.get("storage_key") or "")
        if not storage_key:
            raise HTTPException(status_code=404, detail="数据文件缺少存储键")
        try:
            response = self._minio_client.get_object(bucket_name, storage_key)
        except S3Error as exc:
            raise HTTPException(status_code=502, detail=f"读取数据文件失败: {exc}") from exc

        def _iterator():
            try:
                for block in response.stream(1024 * 1024):
                    yield block
            finally:
                response.close()
                response.release_conn()

        return _iterator()

    def _write_zip_entry(
        self,
        archive: zipfile.ZipFile,
        record: dict[str, Any],
        entry_name: str,
    ) -> None:
        """把一个数据文件从对象存储读出并写入 zip 压缩包。

        Args:
            archive: 已打开待写入的 zip 压缩包。
            record: 数据文件记录。
            entry_name: 文件在压缩包内的条目名。

        Raises:
            HTTPException: 对象存储读取失败时向上抛出。
        """
        info = zipfile.ZipInfo(entry_name, date_time=datetime.now().timetuple()[:6])
        info.compress_type = zipfile.ZIP_DEFLATED
        with archive.open(info, "w") as target:
            for block in self._open_object_stream(record):
                target.write(block)

    def _remove_storage_object(self, record: dict[str, Any]) -> None:
        """删除文件记录对应的 MinIO 存储对象。

        Args:
            record: 数据文件记录。

        Raises:
            HTTPException: 存储对象删除失败。
        """
        bucket_name = str(record.get("storage_bucket") or get_minio_bucket())
        storage_key = str(record.get("storage_key") or "")
        if not storage_key:
            return
        try:
            self._minio_client.remove_object(bucket_name, storage_key)
        except S3Error as exc:
            raise HTTPException(status_code=502, detail=f"删除存储对象失败: {exc}") from exc

    def read_text_file(self, file_id: str, *, max_bytes: int = 200_000) -> dict[str, Any]:
        """读取文本文件尾部内容。

        Args:
            file_id: 数据文件 ID。
            max_bytes: 最多读取的尾部字节数。

        Returns:
            文件元信息和可展示的文本内容。
        """
        record = self._repository.get_file(file_id)
        if record is None:
            raise HTTPException(status_code=404, detail="日志文件不存在")

        content_type = str(record.get("content_type") or "")
        filename = str(record.get("filename") or "")
        if not self._is_text_file(content_type, filename):
            raise HTTPException(status_code=415, detail="该文件不是可直接查看的文本日志")

        bucket_name = str(record.get("storage_bucket") or get_minio_bucket())
        storage_key = str(record.get("storage_key") or "")
        response = None
        try:
            response = self._minio_client.get_object(bucket_name, storage_key)
            payload = response.read()
        except S3Error as exc:
            raise HTTPException(status_code=502, detail=f"读取日志文件失败: {exc}") from exc
        finally:
            if response is not None:
                response.close()
                response.release_conn()

        truncated = len(payload) > max_bytes
        text = payload[-max_bytes:].decode("utf-8", errors="replace") if truncated else payload.decode(
            "utf-8",
            errors="replace",
        )
        if truncated:
            text = text.split("\n", 1)[-1]
        return {
            "file_id": file_id,
            "filename": filename,
            "device_id": record.get("device_id", ""),
            "content_type": content_type,
            "file_size": int(record.get("file_size") or len(payload)),
            "truncated": truncated,
            "content": text,
        }

    @staticmethod
    def _is_text_file(content_type: str, filename: str) -> bool:
        """判断文件是否适合按文本日志展示。

        Args:
            content_type: 文件 MIME 类型。
            filename: 文件名。

        Returns:
            文本文件返回 True。
        """
        normalized_type = content_type.lower()
        if normalized_type.startswith("text/"):
            return True
        # 精确匹配常见文本 MIME，避免子串误判（如 openxmlformats 含 "xml"）。
        if normalized_type in ("application/json", "application/xml", "text/xml") or normalized_type.endswith("+xml"):
            return True
        return filename.lower().endswith((".log", ".txt", ".csv", ".json", ".xml"))

    def list_files_in_window(
        self,
        device_id: str,
        start_at: datetime,
        end_at: datetime,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        """查询设备在入库时间窗内的数据文件。

        Args:
            device_id: 采集设备 ID。
            start_at: 入库时间下界（含）。
            end_at: 入库时间上界（含）。
            limit: 最大返回数量。

        Returns:
            文件记录列表。
        """
        return self._repository.find_files_in_window(
            device_id,
            start_at.astimezone(timezone.utc).isoformat(),
            end_at.astimezone(timezone.utc).isoformat(),
            limit,
        )

    def list_files(self, asset_id: str, limit: int = 200) -> list[dict[str, Any]]:
        """查询指定资产的文件明细。

        Args:
            asset_id: 资产 ID。
            limit: 最大返回数量。

        Returns:
            文件记录列表。
        """
        return self._repository.list_files(asset_id=asset_id, limit=limit)

    @staticmethod
    def _parse_metadata(metadata_text: str) -> dict[str, Any]:
        """解析上传元数据。

        Args:
            metadata_text: JSON 字符串。

        Returns:
            解析后的元数据字典。
        """
        try:
            metadata = json.loads(metadata_text or "{}")
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=400, detail="metadata 不是合法 JSON") from exc
        if not isinstance(metadata, dict):
            raise HTTPException(status_code=400, detail="metadata 必须是对象")
        return metadata

    @staticmethod
    def _require_text(metadata: dict[str, Any], key: str) -> str:
        """读取必填文本字段。

        Args:
            metadata: 元数据字典。
            key: 字段名。

        Returns:
            字段文本值。
        """
        value = metadata.get(key)
        if value is None or str(value).strip() == "":
            raise HTTPException(status_code=400, detail=f"metadata.{key} 不能为空")
        return str(value).strip()

    @staticmethod
    def _resolve_file_size(uploaded_file: UploadFile) -> int:
        """获取上传文件大小。

        Args:
            uploaded_file: 上传文件对象。

        Returns:
            文件大小字节数。
        """
        if uploaded_file.size is not None:
            return int(uploaded_file.size)
        current_position = uploaded_file.file.tell()
        uploaded_file.file.seek(0, 2)
        file_size = int(uploaded_file.file.tell())
        uploaded_file.file.seek(current_position)
        return file_size

    @staticmethod
    def _resolve_created_at(metadata: dict[str, Any]) -> datetime:
        """解析创建时间。

        Args:
            metadata: 元数据字典。

        Returns:
            时间对象，解析失败则返回当前 UTC 时间。
        """
        raw_value = metadata.get("created_at")
        if not raw_value:
            return datetime.now(timezone.utc)
        try:
            return datetime.fromisoformat(str(raw_value).replace("Z", "+00:00"))
        except ValueError:
            return datetime.now(timezone.utc)

    @staticmethod
    def _build_storage_key(
        *,
        device_id: str,
        data_type: str,
        created_at: datetime,
        asset_kind: str,
        root_name: str,
        relative_path: str,
    ) -> str:
        """构造 MinIO 对象 key。

        Args:
            device_id: 设备 ID。
            data_type: 数据类型。
            created_at: 创建时间。
            asset_kind: 资产类型。
            root_name: 根目录名称。
            relative_path: 相对路径。

        Returns:
            对象存储 key。
        """
        date_part = created_at.astimezone(timezone.utc).strftime("%Y/%m/%d")
        normalized_path = relative_path.replace("\\", "/").lstrip("/")
        if asset_kind == "file":
            return f"data-assets/{device_id}/{data_type}/{date_part}/{normalized_path}"
        return (
            f"data-assets/{device_id}/{data_type}/{date_part}/"
            f"{root_name}/{normalized_path}"
        )

    def _ensure_bucket(self, bucket_name: str) -> None:
        """确保 MinIO bucket 存在。

        Args:
            bucket_name: bucket 名称。
        """
        try:
            if not self._minio_client.bucket_exists(bucket_name):
                self._minio_client.make_bucket(bucket_name)
        except S3Error as exc:
            raise HTTPException(status_code=502, detail=f"MinIO bucket 初始化失败: {exc}") from exc


def _to_zip_path(raw_name: str, fallback: str) -> str:
    """把文件记录中的路径或名称规范为安全的 zip 条目路径。

    Args:
        raw_name: 文件记录中的原始相对路径或名称。
        fallback: 规范后为空时使用的兜底名称。

    Returns:
        以 `/` 分隔，不含空片段、当前目录和上级目录片段的相对路径。
    """
    segments = [
        segment
        for segment in re.split(r"[\\/]+", raw_name)
        if segment not in ("", ".", "..")
    ]
    return "/".join(segments) or fallback


def _build_asset_dir_names(records: list[dict[str, Any]]) -> list[str]:
    """为每个资产生成压缩包内的顶层目录名，重名时追加资产 ID 区分。

    Args:
        records: 资产记录列表。

    Returns:
        与资产记录顺序一一对应的目录名列表。
    """
    dir_names: list[str] = []
    used_names: set[str] = set()
    for record in records:
        asset_id = str(record.get("asset_id") or "")
        raw_name = str(
            record.get("root_name") or record.get("filename") or record.get("asset_group_id") or asset_id
        )
        base_name = _to_zip_path(raw_name, asset_id).rsplit("/", 1)[-1]
        dir_name = base_name
        if dir_name in used_names:
            dir_name = f"{base_name} ({asset_id[:8]})"
        if dir_name in used_names:
            dir_name = f"{base_name} ({asset_id})"
        used_names.add(dir_name)
        dir_names.append(dir_name)
    return dir_names


def _safe_remove(path: str) -> None:
    """静默清理临时打包文件。

    Args:
        path: 临时文件路径。
    """
    try:
        os.remove(path)
    except OSError:
        pass

"""将影像存储端口适配到进程内 S3 客户端。"""

from typing import BinaryIO

from stellarmesh_objectstorage import CompletedPart, NotFoundError, StorageError

from app.contexts.imaging.application.dto import (
    MultipartPart,
    MultipartUpload,
    ObjectWriteResult,
    PresignedPart,
    StoredObject,
)
from app.contexts.imaging.application.errors import (
    ObjectStorageObjectNotFoundError,
    ObjectStorageUnavailableError,
)
from app.contexts.imaging.domain import normalize_storage_etag
from app.shared.storage import create_presigned_parts, storage_clients


class S3ObjectStorage:
    async def create_multipart_upload(
        self,
        *,
        bucket: str,
        object_key: str,
        content_type: str,
        metadata: dict[str, str],
        part_count: int,
        expires_in: int,
    ) -> MultipartUpload:
        try:
            upload_id, urls = await create_presigned_parts(
                storage_clients.get(bucket),
                object_key,
                content_type=content_type,
                metadata=metadata,
                part_count=part_count,
                expires_in=expires_in,
            )
        except StorageError as exc:
            raise ObjectStorageUnavailableError(str(exc)) from exc
        return MultipartUpload(
            upload_id=upload_id,
            parts=[
                PresignedPart(part_number=n, url=url) for n, url in enumerate(urls, 1)
            ],
        )

    async def complete_multipart_upload(
        self,
        *,
        bucket: str,
        object_key: str,
        upload_id: str,
        parts: list[MultipartPart],
    ) -> ObjectWriteResult:
        try:
            result = await storage_clients.get(bucket).complete_multipart(
                object_key,
                upload_id,
                [CompletedPart(p.part_number, p.etag) for p in parts],
            )
        except StorageError as exc:
            raise ObjectStorageUnavailableError(str(exc)) from exc
        return ObjectWriteResult(etag=normalize_storage_etag(result.etag))

    async def abort_multipart_upload(
        self,
        *,
        bucket: str,
        object_key: str,
        upload_id: str,
    ) -> None:
        try:
            await storage_clients.get(bucket).abort_multipart(object_key, upload_id)
        except StorageError as exc:
            raise ObjectStorageUnavailableError(str(exc)) from exc

    async def presign_get(
        self, *, bucket: str, object_key: str, expires_in: int
    ) -> str:
        try:
            signed = await storage_clients.get(bucket).presign_get(
                object_key, expires_in=expires_in
            )
            return signed.url
        except StorageError as exc:
            raise ObjectStorageUnavailableError(str(exc)) from exc

    async def stat_object(self, *, bucket: str, object_key: str) -> StoredObject:
        try:
            info = await storage_clients.get(bucket).stat(object_key)
        except NotFoundError as exc:
            raise ObjectStorageObjectNotFoundError(str(exc)) from exc
        except StorageError as exc:
            raise ObjectStorageUnavailableError(str(exc)) from exc
        return StoredObject(
            size=info.size,
            etag=normalize_storage_etag(info.etag),
            metadata=dict(info.metadata),
        )

    async def download_object_to(
        self,
        *,
        bucket: str,
        object_key: str,
        destination: BinaryIO,
    ) -> None:
        try:
            async with storage_clients.get(bucket).open_object(object_key) as stream:
                async for chunk in stream.iter_chunks():
                    destination.write(chunk)
        except NotFoundError as exc:
            raise ObjectStorageObjectNotFoundError(str(exc)) from exc
        except StorageError as exc:
            raise ObjectStorageUnavailableError(str(exc)) from exc

    async def put_object(
        self,
        *,
        bucket: str,
        object_key: str,
        data: bytes,
        content_type: str,
    ) -> ObjectWriteResult:
        try:
            result = await storage_clients.get(bucket).upload_bytes(
                object_key, data, content_type=content_type
            )
        except StorageError as exc:
            raise ObjectStorageUnavailableError(str(exc)) from exc
        return ObjectWriteResult(etag=normalize_storage_etag(result.etag))

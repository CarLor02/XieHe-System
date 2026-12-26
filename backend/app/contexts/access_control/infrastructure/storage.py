"""头像对象存储适配器。"""

from typing import Any

from stellarmesh_objectstorage import CompletedPart, NotFoundError, StorageError

from app.shared.storage import create_presigned_parts, storage_clients


class S3AvatarStorage:
    async def presign_get(
        self, *, bucket: str, object_key: str, expires_in: int
    ) -> str:
        signed = await storage_clients.get(bucket).presign_get(
            object_key, expires_in=expires_in
        )
        return signed.url

    async def create_upload_session(
        self,
        *,
        bucket: str,
        object_key: str,
        content_type: str,
        metadata: dict[str, str],
        part_count: int,
        expires_in: int,
    ) -> dict[str, Any]:
        upload_id, urls = await create_presigned_parts(
            storage_clients.get(bucket),
            object_key,
            content_type=content_type,
            metadata=metadata,
            part_count=part_count,
            expires_in=expires_in,
        )
        return {
            "upload_id": upload_id,
            "parts": [{"part_number": n, "url": url} for n, url in enumerate(urls, 1)],
        }

    async def complete_upload(
        self,
        *,
        bucket: str,
        object_key: str,
        upload_id: str,
        parts: list[dict[str, Any]],
        expected_size: int,
    ) -> str:
        client = storage_clients.get(bucket)
        # 上次合并可能已经成功但数据库尚未提交，不能对同一不可变键重复合并。
        try:
            stat = await client.stat(object_key)
        except NotFoundError:
            result = await client.complete_multipart(
                object_key,
                upload_id,
                [CompletedPart(p["part_number"], p["etag"]) for p in parts],
            )
            stat = await client.stat(object_key)
            if result.etag and result.etag.strip('"') != (stat.etag or "").strip('"'):
                raise StorageError("头像对象 ETag 不一致")
        etag = (stat.etag or "").strip('"')
        if stat.size != expected_size or not etag:
            raise StorageError("头像对象校验失败")
        return etag

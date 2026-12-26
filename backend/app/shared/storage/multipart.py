"""影像和头像共用的分片上传初始化。"""

from stellarmesh_objectstorage import AsyncClient, InvalidRequestError

from app.shared.logging import LogLevel, logger


async def create_presigned_parts(
    client: AsyncClient,
    key: str,
    *,
    content_type: str,
    metadata: dict[str, str],
    part_count: int,
    expires_in: int,
) -> tuple[str, list[str]]:
    if not 1 <= part_count <= 10000:
        raise InvalidRequestError("分片数量必须在 1 到 10000 之间")
    upload = await client.create_multipart(
        key, content_type=content_type, metadata=metadata
    )
    try:
        urls = [
            (
                await client.presign_part(
                    key, upload.upload_id, number, expires_in=expires_in
                )
            ).url
            for number in range(1, part_count + 1)
        ]
    except BaseException:
        # 此时业务层还没有 upload_id，签名失败或任务取消都由这里收回分片。
        try:
            await client.abort_multipart(key, upload.upload_id)
        except Exception as exc:
            logger.emit_event(
                LogLevel.WARNING, message="签名失败后中止分片上传失败", error=exc
            )
        raise
    return upload.upload_id, urls

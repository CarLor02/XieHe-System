import asyncio
from unittest.mock import AsyncMock

import pytest
from stellarmesh_objectstorage import AsyncClient, MultipartUpload, StorageError

from app.core.config import storage_settings
from app.shared.storage import create_presigned_parts, storage_clients


@pytest.mark.asyncio
async def test_signature_endpoints_are_selected_before_signing(monkeypatch):
    for name, value in {
        "STORAGE_ACCESS_KEY": "test",
        "STORAGE_SECRET_KEY": "test",
        "STORAGE_ENDPOINT": "http://minio:9000",
        "MINIO_PUBLIC_ENDPOINT": "https://web.example",
        "STORAGE_AI_ENDPOINT": "http://frontend:3000",
    }.items():
        monkeypatch.setattr(storage_settings, name, value)
    bucket = storage_settings.IMAGE_FILE_BUCKET
    async with storage_clients.open(avatars=True, ai=True):
        for ai, origin in [
            (True, "http://frontend:3000"),
            (False, "https://web.example"),
        ]:
            sdk = storage_clients.get(bucket, for_ai=ai)
            request = await sdk.presign_get("folder/file.png", expires_in=120)
            assert request.url.startswith(f"{origin}/{bucket}/folder/file.png?")
        with pytest.raises(StorageError):
            storage_clients.get(storage_settings.USER_AVATAR_BUCKET, for_ai=True)
    with pytest.raises(StorageError):
        storage_clients.get(bucket)


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [StorageError, asyncio.CancelledError])
async def test_incomplete_signing_aborts_upload(failure):
    sdk = AsyncMock(spec=AsyncClient)
    sdk.create_multipart.return_value = MultipartUpload("file.png", "pending")
    sdk.presign_part.side_effect = failure
    with pytest.raises(failure):
        await create_presigned_parts(
            sdk,
            "file.png",
            content_type="image/png",
            metadata={},
            part_count=2,
            expires_in=900,
        )
    sdk.abort_multipart.assert_awaited_once_with("file.png", "pending")

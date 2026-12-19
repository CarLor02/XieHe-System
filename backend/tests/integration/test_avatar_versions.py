"""通过真实会话和用户记录验证头像版本边界。"""

from datetime import datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from app.contexts.access_control.infrastructure.persistence import (
    AvatarContentHistory,
    AvatarUpload,
    User,
)
from app.contexts.access_control.interface.http.v1.dependencies import (
    get_profile_service,
)
from app.core.system.exceptions import BusinessLogicException, ResourceNotFoundException
from app.shared.clock import utc_now_naive
from app.shared.storage import (
    StorageObjectStat,
    StorageServiceError,
    storage_service_client,
)

pytestmark = pytest.mark.database


@pytest.fixture
def avatars(db_session, monkeypatch):
    db_session.add(
        User(
            id=1,
            username="test",
            real_name="test",
            email="avatar@example.com",
            salt="salt",
            password_hash="hash",
            status="active",
            avatar_storage_bucket="medical-user-avatars",
            avatar_object_key="users/1/avatar",
        )
    )
    db_session.commit()
    monkeypatch.setattr(storage_service_client, "ensure_bucket", AsyncMock())
    monkeypatch.setattr(
        storage_service_client, "presign_get", AsyncMock(return_value="signed")
    )
    monkeypatch.setattr(
        storage_service_client,
        "create_multipart_upload",
        AsyncMock(
            side_effect=[{"upload_id": v, "parts": []} for v in ("first", "second")]
        ),
    )
    return get_profile_service(db_session)


async def start(service):
    return await service.create_avatar_upload_session(
        principal={"id": 1}, filename="name.png", size=7, mime_type="image/png"
    )


async def finish(service, upload_id="first", user_id=1):
    return await service.complete_avatar_upload(
        principal={"id": user_id},
        upload_id=upload_id,
        parts=[{"part_number": 1, "etag": "part"}],
    )


@pytest.mark.asyncio
async def test_avatar_one_owner_one_publish_and_no_replay_after_delete(
    db_session, avatars, monkeypatch
):
    session = await start(avatars)
    assert session.object_key != "users/1/avatar"
    with pytest.raises(ResourceNotFoundException):
        await finish(avatars, user_id=2)
    complete = AsyncMock(return_value={"etag": "etag"})
    stat = StorageObjectStat(
        session.storage_bucket, session.object_key, 7, "etag", "image/png", {}
    )
    monkeypatch.setattr(
        storage_service_client,
        "stat_object",
        AsyncMock(side_effect=[StorageServiceError("missing", status_code=404), stat]),
    )
    monkeypatch.setattr(storage_service_client, "complete_multipart_upload", complete)
    assert (await finish(avatars)).avatar_object_key == session.object_key
    assert (await finish(avatars)).avatar_url == "signed"
    assert complete.await_count == 1
    assert db_session.query(AvatarContentHistory).one().object_key == "users/1/avatar"
    await avatars.delete_avatar({"id": 1})
    assert (await finish(avatars)).avatar_object_key is None


@pytest.mark.asyncio
async def test_avatar_rejects_replaced_expired_and_invalid_sessions(
    db_session, avatars, monkeypatch
):
    first = await start(avatars)
    second = await start(avatars)
    assert first.object_key != second.object_key
    with pytest.raises(BusinessLogicException):
        await finish(avatars)
    stat = StorageObjectStat(
        second.storage_bucket, second.object_key, 6, "etag", "image/png", {}
    )
    monkeypatch.setattr(
        storage_service_client, "stat_object", AsyncMock(return_value=stat)
    )
    with pytest.raises(StorageServiceError):
        await finish(avatars, "second")
    db_session.query(AvatarUpload).filter_by(upload_id="second").one().expires_at = (
        utc_now_naive() - timedelta(minutes=1)
    )
    db_session.commit()
    with pytest.raises(BusinessLogicException):
        await finish(avatars, "second")
    assert db_session.get(User, 1).avatar_object_key == "users/1/avatar"
    assert not db_session.query(AvatarContentHistory).count()


def test_audit_protects_active_and_pending_keys_and_filters_recent_orphans(
    avatars, db_session
):
    from datetime import timezone

    from app.contexts.object_lifecycle.infrastructure.persistence import (
        collect_references,
    )
    from scripts.audit_storage import report

    now = datetime.now()
    old = now - timedelta(days=60)
    bucket = "medical-user-avatars"
    for key in ["users/1/avatar", "pending", "history"]:
        db_session.add(
            AvatarContentHistory(
                user_id=1,
                storage_bucket=bucket,
                object_key=key,
                replaced_at=old,
                purge_after=old,
            )
        )
    db_session.add(
        AvatarUpload(
            user_id=1,
            upload_id="active",
            storage_bucket=bucket,
            object_key="pending",
            expires_at=utc_now_naive() + timedelta(minutes=10),
            expected_size=1,
        )
    )
    db_session.commit()
    refs = collect_references(db_session, cutoff=now - timedelta(days=45), now=now)
    objects = {
        (bucket, key): (1, "etag", "2025-01-01T00:00:00+00:00")
        for key in ["pending", "users/1/avatar", "history", "unused"]
    }
    objects[bucket, "recent"] = (1, "etag", "2026-01-01T00:00:00+00:00")
    audit = report(refs, objects, cutoff=datetime(2025, 12, 1, tzinfo=timezone.utc))
    assert [row["object_key"] for row in audit["expired"]] == ["history"]
    assert [row["object_key"] for row in audit["possible_orphans"]] == ["unused"]

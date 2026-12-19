"""SQLAlchemy adapter for expired image and avatar objects."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app.contexts.access_control.infrastructure.persistence.models import User
from app.contexts.imaging.domain import ImageDerivativeStatus
from app.contexts.imaging.infrastructure.persistence import (
    ImageFile,
    ImageFileDerivative,
)
from app.contexts.object_lifecycle.domain import (
    ObjectCleanupCandidate,
    ObjectOwnerKind,
)

from .object_references import collect_references


class SqlAlchemyObjectCleanupRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list_expired(
        self, cutoff: datetime, *, now: datetime
    ) -> list[ObjectCleanupCandidate]:
        return collect_references(self._session, cutoff=cutoff, now=now).candidates()

    def lock_expired_owner(
        self, candidate: ObjectCleanupCandidate, cutoff: datetime
    ) -> bool:
        # 每个旧软删除对象单独加锁并复核，防止扫描后发生恢复或头像替换。
        if candidate.owner_kind == ObjectOwnerKind.USER_AVATAR:
            user = (
                self._session.query(User)
                .filter_by(id=candidate.owner_id)
                .populate_existing()
                .with_for_update()
                .first()
            )
            return bool(
                user
                and user.avatar_deleted_at
                and user.avatar_deleted_at < cutoff
                and user.avatar_storage_bucket == candidate.bucket
                and user.avatar_object_key == candidate.object_key
            )
        if candidate.owner_kind == ObjectOwnerKind.IMAGE_FILE:
            image = (
                self._session.query(ImageFile)
                .filter_by(id=candidate.owner_id)
                .populate_existing()
                .with_for_update()
                .first()
            )
            return bool(
                image
                and image.is_deleted
                and image.deleted_at
                and image.deleted_at < cutoff
                and image.storage_bucket == candidate.bucket
                and image.object_key == candidate.object_key
            )
        if candidate.owner_kind == ObjectOwnerKind.IMAGE_FILE_DERIVATIVE:
            pair = (
                self._session.query(ImageFile, ImageFileDerivative)
                .join(
                    ImageFileDerivative,
                    ImageFileDerivative.image_file_id == ImageFile.id,
                )
                .filter(ImageFileDerivative.id == candidate.owner_id)
                .populate_existing()
                .with_for_update()
                .first()
            )
            return bool(
                pair
                and pair[0].is_deleted
                and pair[0].deleted_at
                and pair[0].deleted_at < cutoff
                and pair[1].storage_bucket == candidate.bucket
                and pair[1].object_key == candidate.object_key
            )
        return False

    def mark_purged(self, candidate: ObjectCleanupCandidate) -> None:
        if candidate.owner_kind is ObjectOwnerKind.IMAGE_FILE:
            # Image rows remain as soft-deleted audit records; no purge marker exists yet.
            return

        if candidate.owner_kind is ObjectOwnerKind.IMAGE_FILE_DERIVATIVE:
            derivative = self._session.get(ImageFileDerivative, candidate.owner_id)
            if (
                derivative is None
                or derivative.storage_bucket != candidate.bucket
                or derivative.object_key != candidate.object_key
            ):
                return
            derivative.storage_bucket = None
            derivative.object_key = None
            derivative.storage_etag = None
            derivative.status = ImageDerivativeStatus.FAILED.value
            derivative.last_error = "所属影像已删除，派生对象已清理"
            derivative.next_retry_at = None
            derivative.lease_expires_at = None
            return

        if candidate.owner_kind is not ObjectOwnerKind.USER_AVATAR:
            return
        user = self._session.get(User, candidate.owner_id)
        if (
            user is None
            or user.avatar_storage_bucket != candidate.bucket
            or user.avatar_object_key != candidate.object_key
        ):
            return
        user.avatar_storage_bucket = None
        user.avatar_object_key = None
        user.avatar_storage_etag = None
        user.avatar_deleted_at = None

    def commit(self) -> None:
        self._session.commit()

    def rollback(self) -> None:
        self._session.rollback()

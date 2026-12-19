"""头像上传与删除按用户行串行化，存储请求在事务外执行。"""

from datetime import datetime

from sqlalchemy.orm import Session

from app.contexts.access_control.application.ports.avatar_repository import (
    AvatarBinding,
)
from app.core.system.exceptions import BusinessLogicException, ResourceNotFoundException
from app.shared.clock import utc_now_naive

from .avatar_models import AvatarContentHistory, AvatarUpload
from .models import User


class SqlAlchemyAvatarRepository:
    def __init__(self, session: Session):
        self._session = session

    def _lock_user(self, user_id: int) -> User:
        user = (
            self._session.query(User)
            .filter_by(id=user_id, is_deleted=False)
            .populate_existing()
            .with_for_update()
            .first()
        )
        if not user:
            raise ResourceNotFoundException("用户", user_id)
        return user

    def _invalidate_pending(self, user_id: int) -> None:
        self._session.query(AvatarUpload).filter_by(
            user_id=user_id, completed_at=None, cancelled_at=None
        ).update({"cancelled_at": datetime.now()}, synchronize_session=False)

    def register(self, binding: AvatarBinding) -> None:
        self._lock_user(binding.user_id)
        self._invalidate_pending(binding.user_id)
        self._session.add(
            AvatarUpload(
                user_id=binding.user_id,
                upload_id=binding.upload_id,
                storage_bucket=binding.bucket,
                object_key=binding.object_key,
                expected_size=binding.expected_size,
                expires_at=binding.expires_at,
            )
        )
        self._session.commit()

    def _owned(self, user_id: int, upload_id: str, *, lock: bool) -> AvatarUpload:
        query = (
            self._session.query(AvatarUpload)
            .filter_by(user_id=user_id, upload_id=upload_id)
            .populate_existing()
        )
        row = (query.with_for_update() if lock else query).first()
        if row is None or row.upload_id != upload_id:
            raise ResourceNotFoundException("头像上传会话")
        if row.cancelled_at or (
            not row.completed_at and row.expires_at <= utc_now_naive()
        ):
            raise BusinessLogicException("头像上传会话已失效，请重新上传")
        return row

    def lookup(self, user_id: int, upload_id: str) -> AvatarBinding:
        row = self._owned(user_id, upload_id, lock=False)
        binding = AvatarBinding(
            user_id,
            upload_id,
            row.storage_bucket,
            row.object_key,
            row.expected_size,
            row.expires_at,
            row.completed_at is not None,
        )
        self._session.rollback()
        return binding

    def publish(
        self, binding: AvatarBinding, etag: str, *, purge_after: datetime
    ) -> None:
        user = self._lock_user(binding.user_id)
        row = self._owned(binding.user_id, binding.upload_id, lock=True)
        if row.completed_at:
            self._session.rollback()
            return
        now = datetime.now()
        if user.avatar_object_key and user.avatar_storage_bucket:
            self._session.add(
                AvatarContentHistory(
                    user_id=user.id,
                    storage_bucket=user.avatar_storage_bucket,
                    object_key=user.avatar_object_key,
                    storage_etag=user.avatar_storage_etag,
                    replaced_at=now,
                    purge_after=purge_after,
                )
            )
        user.avatar_storage_bucket = row.storage_bucket
        user.avatar_object_key = row.object_key
        user.avatar_storage_etag = etag
        user.avatar_deleted_at = None
        row.completed_at = now
        self._session.commit()

    def mark_deleted(self, user_id: int) -> bool:
        user = self._lock_user(user_id)
        self._invalidate_pending(user_id)
        deleted = bool(user.avatar_object_key and not user.avatar_deleted_at)
        if deleted:
            user.avatar_deleted_at = datetime.now()
        self._session.commit()
        return deleted

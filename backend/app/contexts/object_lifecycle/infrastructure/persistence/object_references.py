"""仅投影引用和保留时间，避免扫描时加载影像标注和患者信息。"""

from collections import Counter
from datetime import datetime

from sqlalchemy.orm import Session

from app.contexts.access_control.infrastructure.persistence import (
    AvatarContentHistory,
    AvatarUpload,
    User,
)
from app.contexts.imaging.domain import (
    ACTIVE_UPLOAD_SESSION_STATUSES,
    AITaskStatusEnum,
    ImageDerivativeStatus,
)
from app.contexts.imaging.infrastructure.persistence import (
    AITask,
    ImageFile,
    ImageFileContentHistory,
    ImageFileDerivative,
    ImageUploadSession,
)
from app.contexts.object_lifecycle.domain import ObjectCleanupCandidate, ObjectOwnerKind
from app.contexts.object_lifecycle.domain.inventory import ObjectReferences
from app.shared.clock import utc_now_naive


def collect_references(
    db: Session, *, cutoff: datetime, now: datetime
) -> ObjectReferences:
    counts: Counter[tuple[str, str]] = Counter()
    expired: list[ObjectCleanupCandidate] = []
    expired_images: set[int] = set()
    busy = {
        row.id
        for row in db.query(AITask.image_file_id.label("id")).filter(
            AITask.is_deleted.is_(False),
            AITask.status.in_([AITaskStatusEnum.PENDING, AITaskStatusEnum.RUNNING]),
        )
    }
    busy.update(
        row.image_file_id
        for row in db.query(ImageFileDerivative.image_file_id).filter(
            ImageFileDerivative.status == ImageDerivativeStatus.PROCESSING.value
        )
    )
    for row in db.query(
        ImageFile.id,
        ImageFile.storage_bucket,
        ImageFile.object_key,
        ImageFile.is_deleted,
        ImageFile.deleted_at,
    ):
        counts[row.storage_bucket, row.object_key] += 1
        if (
            row.is_deleted
            and row.deleted_at
            and row.deleted_at < cutoff
            and row.id not in busy
        ):
            expired_images.add(row.id)
            expired.append(
                ObjectCleanupCandidate(
                    ObjectOwnerKind.IMAGE_FILE,
                    row.id,
                    row.storage_bucket,
                    row.object_key,
                )
            )
    for derivative in db.query(
        ImageFileDerivative.id,
        ImageFileDerivative.image_file_id,
        ImageFileDerivative.storage_bucket,
        ImageFileDerivative.object_key,
    ):
        if derivative.storage_bucket and derivative.object_key:
            counts[derivative.storage_bucket, derivative.object_key] += 1
            if derivative.image_file_id in expired_images:
                expired.append(
                    ObjectCleanupCandidate(
                        ObjectOwnerKind.IMAGE_FILE_DERIVATIVE,
                        derivative.id,
                        derivative.storage_bucket,
                        derivative.object_key,
                    )
                )
    for user in db.query(
        User.id,
        User.avatar_storage_bucket,
        User.avatar_object_key,
        User.avatar_deleted_at,
    ).filter(User.avatar_object_key.isnot(None)):
        if user.avatar_storage_bucket and user.avatar_object_key:
            counts[user.avatar_storage_bucket, user.avatar_object_key] += 1
            if user.avatar_deleted_at and user.avatar_deleted_at < cutoff:
                expired.append(
                    ObjectCleanupCandidate(
                        ObjectOwnerKind.USER_AVATAR,
                        user.id,
                        user.avatar_storage_bucket,
                        user.avatar_object_key,
                    )
                )
    _add_history(db, counts, expired, busy, cutoff, now)
    counts.update(
        (s.storage_bucket, s.object_key)
        for s in db.query(
            ImageUploadSession.storage_bucket, ImageUploadSession.object_key
        ).filter(
            ImageUploadSession.status.in_(
                [s.value for s in ACTIVE_UPLOAD_SESSION_STATUSES]
            )
        )
    )
    counts.update(
        (a.storage_bucket, a.object_key)
        for a in db.query(AvatarUpload.storage_bucket, AvatarUpload.object_key).filter(
            AvatarUpload.completed_at.is_(None),
            AvatarUpload.cancelled_at.is_(None),
            AvatarUpload.expires_at > utc_now_naive(),
        )
    )
    return ObjectReferences(counts, expired)


def _add_history(
    db: Session,
    counts: Counter[tuple[str, str]],
    expired: list[ObjectCleanupCandidate],
    busy: set[int],
    cutoff: datetime,
    now: datetime,
) -> None:
    for history in db.query(
        ImageFileContentHistory.id,
        ImageFileContentHistory.image_file_id,
        ImageFileContentHistory.storage_bucket,
        ImageFileContentHistory.object_key,
        ImageFileContentHistory.purge_after,
        ImageFileContentHistory.replaced_at,
    ).filter(ImageFileContentHistory.purged_at.is_(None)):
        counts[history.storage_bucket, history.object_key] += 1
        if (
            history.image_file_id not in busy
            and history.purge_after <= now
            and history.replaced_at < cutoff
        ):
            expired.append(
                ObjectCleanupCandidate(
                    ObjectOwnerKind.IMAGE_HISTORY,
                    history.id,
                    history.storage_bucket,
                    history.object_key,
                )
            )
    for avatar in db.query(
        AvatarContentHistory.id,
        AvatarContentHistory.storage_bucket,
        AvatarContentHistory.object_key,
        AvatarContentHistory.purge_after,
        AvatarContentHistory.replaced_at,
    ).filter(AvatarContentHistory.purged_at.is_(None)):
        counts[avatar.storage_bucket, avatar.object_key] += 1
        if avatar.purge_after <= now and avatar.replaced_at < cutoff:
            expired.append(
                ObjectCleanupCandidate(
                    ObjectOwnerKind.AVATAR_HISTORY,
                    avatar.id,
                    avatar.storage_bucket,
                    avatar.object_key,
                )
            )

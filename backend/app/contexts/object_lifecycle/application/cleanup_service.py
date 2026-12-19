"""Use case for physically deleting expired soft-deleted objects."""

from __future__ import annotations

from datetime import datetime

from app.contexts.object_lifecycle.domain import ObjectOwnerKind, ObjectRetentionPolicy

from .dto import ObjectCleanupFailure, ObjectCleanupResult
from .errors import ObjectDeletionError
from .ports import ObjectCleanupRepository, ObjectDeletionGateway


class CleanupExpiredObjectsService:
    def __init__(
        self,
        repository: ObjectCleanupRepository,
        deletion_gateway: ObjectDeletionGateway,
        policy: ObjectRetentionPolicy = ObjectRetentionPolicy(),
    ) -> None:
        self._repository = repository
        self._deletion_gateway = deletion_gateway
        self._policy = policy

    async def run(self, *, now: datetime, dry_run: bool = True) -> ObjectCleanupResult:
        deleted_count = 0
        failures: list[ObjectCleanupFailure] = []
        try:
            cutoff = self._policy.cutoff(now)
            candidates = self._repository.list_expired(cutoff, now=now)
            self._repository.rollback()
            if dry_run:
                return ObjectCleanupResult(
                    candidates=tuple(candidates), deleted_count=0, failures=()
                )
            for candidate in candidates:
                # 历史对象尚无备份完成凭证，只报告，不允许进入删除流程。
                if candidate.owner_kind in {
                    ObjectOwnerKind.IMAGE_HISTORY,
                    ObjectOwnerKind.AVATAR_HISTORY,
                }:
                    continue
                if not self._repository.lock_expired_owner(candidate, cutoff):
                    self._repository.rollback()
                    continue
                try:
                    await self._deletion_gateway.delete_object(
                        bucket=candidate.bucket,
                        object_key=candidate.object_key,
                    )
                except ObjectDeletionError as exc:
                    self._repository.rollback()
                    failures.append(
                        ObjectCleanupFailure(candidate=candidate, message=str(exc))
                    )
                    continue

                self._repository.mark_purged(candidate)
                self._repository.commit()
                deleted_count += 1
        except Exception:
            self._repository.rollback()
            raise

        return ObjectCleanupResult(
            candidates=tuple(candidates),
            deleted_count=deleted_count,
            failures=tuple(failures),
        )

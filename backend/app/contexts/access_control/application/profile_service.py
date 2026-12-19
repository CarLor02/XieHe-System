"""个人资料与头像应用用例。"""

from __future__ import annotations

import math
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

from app.core.config import settings
from app.core.system.exceptions import BusinessLogicException, ResourceNotFoundException
from app.shared.clock import utc_now_naive

from .dto import AccessPrincipal, AvatarUploadSession, UserProfile
from .ports import AvatarStorage, IdentityRepository
from .ports.avatar_repository import AvatarBinding, AvatarRepository


class ProfileService:
    def __init__(
        self,
        repository: IdentityRepository,
        avatar_storage: AvatarStorage,
        avatars: AvatarRepository,
    ) -> None:
        self._repository = repository
        self._avatar_storage = avatar_storage
        self._avatars = avatars

    async def get_profile(self, principal: AccessPrincipal) -> UserProfile:
        profile = self._required_profile(self._principal_id(principal))
        return await self._with_avatar_url(profile)

    async def update_profile(
        self, principal: AccessPrincipal, changes: dict[str, Any]
    ) -> UserProfile:
        user_id = self._principal_id(principal)
        phone = changes.get("phone")
        if phone and self._repository.phone_in_use(phone, excluding_user_id=user_id):
            raise BusinessLogicException("该手机号已被使用")
        profile = self._repository.update_profile(user_id, changes)
        if not profile:
            raise ResourceNotFoundException("用户", user_id)
        return await self._with_avatar_url(profile)

    async def create_avatar_upload_session(
        self,
        *,
        principal: AccessPrincipal,
        filename: str,
        size: int,
        mime_type: str,
    ) -> AvatarUploadSession:
        suffix = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}.get(
            mime_type
        )
        if not suffix:
            raise BusinessLogicException("不支持的头像文件类型")
        user_id = self._principal_id(principal)
        bucket = settings.USER_AVATAR_BUCKET
        object_key = f"users/{user_id}/avatars/{uuid4()}.{suffix}"
        part_size = settings.STORAGE_MULTIPART_PART_SIZE
        result = await self._avatar_storage.create_upload_session(
            bucket=bucket,
            object_key=object_key,
            content_type=mime_type,
            metadata={"user-id": str(user_id), "original-filename": filename},
            part_count=max(1, math.ceil(size / part_size)),
            expires_in=settings.STORAGE_PRESIGN_EXPIRES_SECONDS,
        )
        self._avatars.register(
            AvatarBinding(
                user_id=user_id,
                upload_id=str(result["upload_id"]),
                bucket=bucket,
                object_key=object_key,
                expected_size=size,
                expires_at=utc_now_naive()
                + timedelta(seconds=settings.STORAGE_PRESIGN_EXPIRES_SECONDS),
            )
        )
        return AvatarUploadSession(
            storage_bucket=bucket,
            object_key=object_key,
            upload_id=str(result["upload_id"]),
            part_size=part_size,
            expires_in=settings.STORAGE_PRESIGN_EXPIRES_SECONDS,
            parts=list(result["parts"]),
        )

    async def complete_avatar_upload(
        self,
        *,
        principal: AccessPrincipal,
        upload_id: str,
        parts: list[dict[str, Any]],
    ) -> UserProfile:
        user_id = self._principal_id(principal)
        binding = self._avatars.lookup(user_id, upload_id)
        if not binding.completed:
            etag = await self._avatar_storage.complete_upload(
                bucket=binding.bucket,
                object_key=binding.object_key,
                upload_id=upload_id,
                parts=parts,
                expected_size=binding.expected_size,
            )
            self._avatars.publish(
                binding,
                etag,
                purge_after=datetime.now()
                + timedelta(days=settings.OBJECT_RETENTION_DAYS),
            )
        return await self._with_avatar_url(self._required_profile(user_id))

    async def delete_avatar(
        self, principal: AccessPrincipal
    ) -> tuple[UserProfile, bool]:
        user_id = self._principal_id(principal)
        deleted = self._avatars.mark_deleted(user_id)
        return self._required_profile(user_id), deleted

    async def _with_avatar_url(self, profile: UserProfile) -> UserProfile:
        if (
            profile.avatar_deleted
            or not profile.avatar_storage_bucket
            or not profile.avatar_object_key
        ):
            return profile
        try:
            avatar_url = await self._avatar_storage.presign_get(
                bucket=profile.avatar_storage_bucket,
                object_key=profile.avatar_object_key,
                expires_in=settings.STORAGE_PRESIGN_EXPIRES_SECONDS,
            )
        except Exception:
            return profile
        return replace(profile, avatar_url=avatar_url)

    def _required_profile(self, user_id: int) -> UserProfile:
        profile = self._repository.get_profile(user_id)
        if not profile:
            raise ResourceNotFoundException("用户", user_id)
        return profile

    @staticmethod
    def _principal_id(principal: AccessPrincipal) -> int:
        raw_id = principal.get("id") or principal.get("user_id")
        if raw_id is None:
            raise ResourceNotFoundException("用户")
        try:
            return int(raw_id)
        except (TypeError, ValueError):
            raise ResourceNotFoundException("用户") from None

"""头像上传会话的事务边界。"""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True, slots=True)
class AvatarBinding:
    user_id: int
    upload_id: str
    bucket: str
    object_key: str
    expected_size: int
    expires_at: datetime
    completed: bool = False


class AvatarRepository(Protocol):
    def register(self, binding: AvatarBinding) -> None: ...

    def lookup(self, user_id: int, upload_id: str) -> AvatarBinding: ...

    def publish(
        self, binding: AvatarBinding, etag: str, *, purge_after: datetime
    ) -> None: ...

    def mark_deleted(self, user_id: int) -> bool: ...

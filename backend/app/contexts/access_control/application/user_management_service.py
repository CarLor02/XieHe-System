"""超级管理员的用户管理用例。"""

from app.contexts.access_control.domain import AuthenticatedIdentity
from app.core.system.exceptions import AuthorizationException, BusinessLogicException

from .dto import AccessPrincipal, DirectoryUserData
from .ports import IdentityRepository, PasswordHasher


class UserManagementService:
    def __init__(
        self, repository: IdentityRepository, password_hasher: PasswordHasher
    ) -> None:
        self._repository = repository
        self._password_hasher = password_hasher

    def _require_superuser(self, principal: AccessPrincipal) -> None:
        if principal["is_superuser"]:
            # 令牌可能早于停用或降权操作，管理操作以当前数据库身份为准。
            actor = self._repository.find_active_by_id(int(principal["id"]))
            if actor and actor.is_superuser:
                return
        raise AuthorizationException("需要超级管理员权限")

    def list_users(self, principal: AccessPrincipal) -> list[DirectoryUserData]:
        self._require_superuser(principal)
        return self._repository.list_users()

    async def create_user(
        self,
        principal: AccessPrincipal,
        *,
        username: str,
        email: str,
        password: str,
        confirm_password: str,
        full_name: str,
        phone: str | None,
    ) -> AuthenticatedIdentity:
        self._require_superuser(principal)
        if password != confirm_password:
            raise BusinessLogicException("密码和确认密码不匹配")
        if self._repository.find_active_by_login(username):
            raise BusinessLogicException("用户名已存在")
        if self._repository.find_active_by_login(email):
            raise BusinessLogicException("邮箱已被使用")
        normalized_phone = phone.strip() if phone else None
        normalized_phone = normalized_phone or None
        password_hash = await self._password_hasher.hash(password)
        return self._repository.create_user(
            username=username,
            email=email,
            phone=normalized_phone,
            full_name=full_name,
            password_hash=password_hash,
        )

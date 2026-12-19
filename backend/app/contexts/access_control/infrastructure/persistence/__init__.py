"""访问控制 SQLAlchemy 持久化公开入口。"""

from .avatar_models import AvatarContentHistory, AvatarUpload
from .avatar_repository import SqlAlchemyAvatarRepository
from .models import Department, Permission, Role, RolePermission, User, UserRole
from .repository import SqlAlchemyIdentityRepository

__all__ = [
    "AvatarContentHistory",
    "AvatarUpload",
    "SqlAlchemyAvatarRepository",
    "Department",
    "Permission",
    "Role",
    "RolePermission",
    "SqlAlchemyIdentityRepository",
    "User",
    "UserRole",
]

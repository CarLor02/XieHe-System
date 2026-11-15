"""业务 POST 请求；路由参数与筛选条件统一放入 JSON body。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class RequestGetUsers(BaseModel):
    pass


class CreateUserRequest(BaseModel):
    """由超级管理员创建普通用户。"""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(
        ...,
        min_length=3,
        max_length=50,
        pattern=r"^[a-zA-Z0-9_]+$",
        description="用户名",
    )
    email: EmailStr = Field(..., max_length=100, description="邮箱地址")
    password: str = Field(..., min_length=6, max_length=128, description="密码")
    confirm_password: str = Field(
        ..., min_length=6, max_length=128, description="确认密码"
    )
    full_name: str = Field(..., min_length=2, max_length=50, description="姓名")
    phone: str | None = Field(None, max_length=20, description="手机号")


class CreateUserResult(BaseModel):
    id: int
    username: str


class DirectoryUser(BaseModel):
    id: int
    username: str
    email: str
    full_name: str
    is_active: bool
    created_at: str
    updated_at: str


class UserDirectoryResult(BaseModel):
    users: list[DirectoryUser]

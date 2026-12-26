"""超级管理员用户管理 HTTP 接口。"""

from fastapi import APIRouter, Depends

from app.contexts.access_control.application import (
    AccessPrincipal,
    UserManagementService,
)
from app.core.system.response import ApiResponse, success_response
from app.shared.logging import LogLevel, logger

from ..dependencies import get_current_active_user, get_user_management_service
from ..schemas.users import (
    CreateUserRequest,
    CreateUserResult,
    RequestGetUsers,
    UserDirectoryResult,
)

router = APIRouter()


@router.post(
    "/users/list",
    summary="超级管理员查询用户列表",
    response_model=ApiResponse[UserDirectoryResult],
    operation_id="get_users",
)
async def get_users(
    request: RequestGetUsers,
    principal: AccessPrincipal = Depends(get_current_active_user),
    service: UserManagementService = Depends(get_user_management_service),
) -> dict[str, object]:
    return success_response(
        data={"users": service.list_users(principal)}, message="获取用户列表成功"
    )


@router.post(
    "/users/create",
    summary="超级管理员创建普通用户",
    response_model=ApiResponse[CreateUserResult],
    operation_id="create_user",
)
async def create_user(
    request: CreateUserRequest,
    principal: AccessPrincipal = Depends(get_current_active_user),
    service: UserManagementService = Depends(get_user_management_service),
) -> dict[str, object]:
    user = await service.create_user(
        principal,
        username=request.username,
        email=str(request.email),
        password=request.password,
        confirm_password=request.confirm_password,
        full_name=request.full_name,
        phone=request.phone,
    )
    logger.emit_event(
        LogLevel.INFO,
        message="管理员创建用户",
        metadata={"actor_id": principal["id"], "user_id": user.id},
    )
    return success_response(
        data={"id": user.id, "username": user.username}, message="用户创建成功"
    )

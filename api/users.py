from core.auth import AdminOrSuperAdmin
from db.dependencies import get_db
from fastapi import APIRouter, Depends, Query, status
from models.user import User
from schemas.user import (CreateUserRequest, UpdateUserRequest,
                          UpdateUserRoleRequest, UpdateUserStatusRequest,
                          UserListResponse, UserResponse)
from services.user import UserService
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(
    prefix="/users",
    tags=["Users"],
)


# ============================================================
# Dependency
# ============================================================

async def get_user_service(
    db: AsyncSession = Depends(get_db),
) -> UserService:
    return UserService(db=db)


# ============================================================
# Create User
# ============================================================

@router.post(
    "/",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_user(
    payload: CreateUserRequest,
    current_user: User = Depends(
        AdminOrSuperAdmin
    ),
    service: UserService = Depends(
        get_user_service
    ),
) -> UserResponse:
    """
    Create a new application user.

    Route access:
        ADMIN
        SUPER_ADMIN

    Detailed role-assignment rules are enforced
    inside UserService.
    """

    user = await service.create_user(
        actor=current_user,
        payload=payload,
    )

    return UserResponse.model_validate(user)

# ============================================================
# List Users
# ============================================================

@router.get(
    "/",
    response_model=UserListResponse,
    status_code=status.HTTP_200_OK,
)
async def list_users(
    offset: int = Query(
        default=0,
        ge=0,
    ),
    limit: int = Query(
        default=50,
        ge=1,
        le=100,
    ),
    current_user: User = Depends(
        AdminOrSuperAdmin
    ),
    service: UserService = Depends(
        get_user_service
    ),
) -> UserListResponse:
    """
    Return a paginated list of application users.

    Route access:
        ADMIN
        SUPER_ADMIN
    """

    users, total = await service.list_users(
        offset=offset,
        limit=limit,
    )

    return UserListResponse(
        items=[
            UserResponse.model_validate(user)
            for user in users
        ],
        total=total,
        offset=offset,
        limit=limit,
    )


# ============================================================
# Get User
# ============================================================

@router.get(
    "/{user_id}",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
)
async def get_user(
    user_id: int,
    current_user: User = Depends(
        AdminOrSuperAdmin
    ),
    service: UserService = Depends(
        get_user_service
    ),
) -> UserResponse:
    """
    Get a user by ID.

    Route access:
        ADMIN
        SUPER_ADMIN
    """

    user = await service.get_user(
        actor=current_user,
        user_id=user_id,
    )

    return UserResponse.model_validate(user)


# ============================================================
# Change User Role
# ============================================================

@router.patch(
    "/{user_id}/role",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
)
async def change_user_role(
    user_id: int,
    payload: UpdateUserRoleRequest,
    current_user: User = Depends(
        AdminOrSuperAdmin
    ),
    service: UserService = Depends(
        get_user_service
    ),
) -> UserResponse:
    """
    Change the role of an existing user.

    Route access:
        SUPER_ADMIN only.

    Additional protections are enforced
    inside UserService.
    """

    user = await service.change_user_role(
        actor=current_user,
        user_id=user_id,
        payload=payload,
    )

    return UserResponse.model_validate(user)


# ============================================================
# Activate / Deactivate User
# ============================================================

@router.patch(
    "/{user_id}/status",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
)
async def update_user_status(
    user_id: int,
    payload: UpdateUserStatusRequest,
    current_user: User = Depends(
        AdminOrSuperAdmin
    ),
    service: UserService = Depends(
        get_user_service
    ),
) -> UserResponse:
    """
    Activate or deactivate a user.

    Route access:
        ADMIN
        SUPER_ADMIN

    Additional protections are enforced
    inside UserService.
    """

    user = await service.update_user_status(
        actor=current_user,
        user_id=user_id,
        payload=payload,
    )

    return UserResponse.model_validate(user)

# ============================================================
# Update User
# ============================================================

@router.patch(
    "/{user_id}",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
)
async def update_user(
    user_id: int,
    payload: UpdateUserRequest,
    current_user: User = Depends(
        AdminOrSuperAdmin
    ),
    service: UserService = Depends(
        get_user_service
    ),
) -> UserResponse:
    """
    Update a user's normal profile attributes.

    Role and account status have dedicated endpoints.

    Route access:
        ADMIN
        SUPER_ADMIN
    """

    user = await service.update_user(
        actor=current_user,
        user_id=user_id,
        payload=payload,
    )

    return UserResponse.model_validate(
        user
    )
from typing import Annotated

from core.exceptions import AuthenticationError, AuthorizationError
from core.security import verify_access_token
from db.dependencies import get_db
from fastapi import Cookie, Depends
from models.user import User, UserRole
from repositories.user import UserRepository
from sqlalchemy.ext.asyncio import AsyncSession

ACCESS_TOKEN_COOKIE = "access_token"


# ============================================================
# Current User
# ============================================================

async def get_current_user(
    access_token: str | None = Cookie(
        default=None,
        alias=ACCESS_TOKEN_COOKIE,
    ),
    db: AsyncSession = Depends(get_db),
) -> User:
    """
    Resolve the currently authenticated user from the
    access-token HttpOnly cookie.

    Authentication flow:

        Cookie
          ↓
        JWT verification
          ↓
        user id (sub)
          ↓
        UserRepository
          ↓
        active User
    """

    if access_token is None:
        raise AuthenticationError(
            "Authentication required."
        )

    payload = verify_access_token(access_token)

    if payload is None:
        raise AuthenticationError(
            "Invalid or expired access token."
        )

    user_id = payload.get("sub")

    if user_id is None:
        raise AuthenticationError(
            "Invalid access token."
        )

    try:
        user_id_int = int(user_id)
    except (TypeError, ValueError):
        raise AuthenticationError(
            "Invalid access token."
        ) from None

    repository = UserRepository(db)

    user = await repository.get_by_id(user_id_int)

    if user is None:
        raise AuthenticationError(
            "User account was not found."
        )

    if not user.is_active:
        raise AuthenticationError(
            "User account is inactive."
        )

    return user


CurrentUser = Annotated[
    User,
    Depends(get_current_user),
]


# ============================================================
# Role Authorization
# ============================================================

class RequireRole:
    """
    Reusable role-based authorization dependency.

    Example:

        current_user: User = Depends(
            RequireRole(UserRole.ADMIN)
        )

    """

    def __init__(self, *allowed_roles: UserRole) -> None:  # * means accept a variable number of arguments i.e. more than one arguments
        self.allowed_roles = allowed_roles  # Inside __init__, all those arguments are collected into a tuple and stored in self.allowed_roles.


    # In Python, defining __call__ makes an object callable like a function.
    # That means you can use an instance of the class as if it were a function.
    # FastAPI takes advantage of this: when you write Depends(RequireRole(...)), FastAPI will call the object during request handling.

    async def __call__(
        self,
        current_user: CurrentUser,
    ) -> User:

        if current_user.role not in self.allowed_roles:
            raise AuthorizationError(
                "You do not have permission to perform "
                "this operation."
            )

        return current_user


# ============================================================
# Reusable role dependencies
# ============================================================

SuperAdminOnly = RequireRole(
    UserRole.SUPER_ADMIN,
)

AdminOnly = RequireRole(
    UserRole.ADMIN,
)

AdminOrSuperAdmin = RequireRole(
    UserRole.SUPER_ADMIN,
    UserRole.ADMIN,
)

AdminOrSuperAdminUser = Annotated[
    User,
    Depends(AdminOrSuperAdmin),
]

# ============================================================
# Authenticated User
# ============================================================

async def get_authenticated_user(
    current_user: CurrentUser,
) -> User:
    """
    Return the authenticated active user.

    Authentication is already performed by get_current_user().
    No role restriction is applied here.
    """
    return current_user


AuthenticatedUser = Annotated[
    User,
    Depends(get_authenticated_user),
]
from models.user import UserRole
from pydantic import BaseModel, ConfigDict, EmailStr, Field

# ============================================================
# Create User
# ============================================================

class CreateUserRequest(BaseModel):
    """
    Request used by authorized administrators to create
    a new application user.

    The service layer will validate whether the currently
    authenticated administrator is allowed to assign
    the requested role.
    """

    username: str = Field(
        min_length=1,
        max_length=100,
    )

    email: EmailStr
    
    password: str = Field(
        min_length=8,
        max_length=128,
    )

    role: UserRole


# ============================================================
# Update User
# ============================================================

class UpdateUserRequest(BaseModel):
    """
    Update basic user information.

    Role and account status are intentionally handled
    through separate endpoints.
    """

    username: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
    )
    
    email: EmailStr | None = None


# ============================================================
# Change User Role
# ============================================================

class UpdateUserRoleRequest(BaseModel):
    """
    Change the role of an existing user.

    Authorization rules are enforced in UserService.
    """

    role: UserRole


# ============================================================
# Change User Status
# ============================================================

class UpdateUserStatusRequest(BaseModel):
    """
    Activate or deactivate an existing user.
    """

    is_active: bool


# ============================================================
# User Response
# ============================================================

class UserResponse(BaseModel):
    """
    Safe public/administrative representation of a user.

    Password hashes and authentication secrets are never
    exposed.
    """

    model_config = ConfigDict(
        from_attributes=True,
    )

    id: int
    username: str
    email: EmailStr
    role: UserRole
    is_active: bool
    is_2fa_enabled: bool
    
class UserListResponse(BaseModel):

    items: list[UserResponse]

    total: int

    offset: int

    limit: int  
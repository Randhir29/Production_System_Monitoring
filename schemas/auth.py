from pydantic import BaseModel, ConfigDict, EmailStr, Field


class LoginRequest(BaseModel):
    """
    Credentials supplied by the user during login.
    """

    username: str = Field(
        min_length=1,
        max_length=100,
    )

    password: str = Field(
        min_length=1,
        max_length=128,
    )


class RegisterRequest(BaseModel):
    """
    Request for creating a new application user.

    The role is intentionally not accepted from the client.
    New users are created as NORMAL_USER.
    """

    username: str = Field(
        min_length=3,
        max_length=100,
    )

    password: str = Field(
        min_length=12,
        max_length=128,
    )

class UserResponse(BaseModel):
    """
    Public representation of an authenticated user.

    Password hashes and authentication secrets are
    intentionally excluded.
    """

    model_config = ConfigDict(
        from_attributes=True,
    )

    id: int
    username: str
    role: str
    is_active: bool
    is_2fa_enabled: bool


class AuthResponse(BaseModel):
    """
    Response returned after successful authentication.

    Tokens themselves are NOT returned in the response body.
    They will be delivered through HttpOnly cookies.
    """

    user: UserResponse
    message: str = "Authentication successful."

class ForgotPasswordRequest(BaseModel):
    """
    Request to initiate password recovery.
    """

    email: EmailStr

class ResetPasswordRequest(BaseModel):
    """
    Request to complete a password reset.
    """

    token: str = Field(
        min_length=1,
        max_length=512,
    )

    new_password: str = Field(
        min_length=12,
        max_length=128,
    )
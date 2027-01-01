# app/api/auth.py

from core.auth import AuthenticatedUser
from core.config import settings
from core.exceptions import BusinessRuleError
from db.dependencies import get_db
from fastapi import APIRouter, Cookie, Depends, Response, status
from schemas.auth import (AuthResponse, ForgotPasswordRequest, LoginRequest,
                          ResetPasswordRequest, UserResponse)
from services.auth import AuthService
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(
    prefix="/auth",
    tags=["Authentication"],
)


# ============================================================
# Configuration
# ============================================================

ACCESS_TOKEN_COOKIE = "access_token"
REFRESH_TOKEN_COOKIE = "refresh_token"

# Production should always use True.
#COOKIE_SECURE = True

ACCESS_TOKEN_MAX_AGE = 15 * 60
REFRESH_TOKEN_MAX_AGE = 30 * 24 * 60 * 60


# ============================================================
# Dependency
# ============================================================

async def get_auth_service(
    db: AsyncSession = Depends(get_db),
) -> AuthService:
    return AuthService(db=db)


# ============================================================
# Login
# ============================================================

@router.post(
    "/login",
    response_model=AuthResponse,
    status_code=status.HTTP_200_OK,
)
async def login(
    payload: LoginRequest,
    response: Response,
    service: AuthService = Depends(get_auth_service),
) -> AuthResponse:

    try:
        (
            user,
            access_token,
            refresh_token,
        ) = await service.authenticate(payload)

    except BusinessRuleError:
        # Do not reveal whether the username or password
        # was incorrect.
        raise

    # --------------------------------------------------------
    # Access Token Cookie
    # --------------------------------------------------------

    response.set_cookie(
        key=ACCESS_TOKEN_COOKIE,
        value=access_token,
        max_age= settings.access_token_expire_minutes * 60,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )

    # --------------------------------------------------------
    # Refresh Token Cookie
    # --------------------------------------------------------

    response.set_cookie(
        key=REFRESH_TOKEN_COOKIE,
        value=refresh_token,
        max_age=settings.refresh_token_expire_days * 24 * 60 * 60,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/auth",
    )

    # The cookie is scoped to the whole site (path="/").
    # It will be sent in normal navigation and same‑site requests, but blocked in most cross‑site contexts (samesite="lax").

    return AuthResponse(
        user=UserResponse.model_validate(user),
        message="Authentication successful.",
    )


# ============================================================
# Refresh
# ============================================================

@router.post(
    "/refresh",
    response_model=AuthResponse,
    status_code=status.HTTP_200_OK,
)
async def refresh(
    response: Response,
    refresh_token: str | None = Cookie(  # FastAPI provides Cookie as a dependency helper. It tells FastAPI to read the cookie named REFRESH_TOKEN_COOKIE from the request, assign it to the parameter refresh_token, and default to None if missing.
        default=None,
        alias=REFRESH_TOKEN_COOKIE, 
    ),
    service: AuthService = Depends(get_auth_service),
) -> AuthResponse:
    """
    Rotate the refresh token and issue a new access token.

    The refresh token is read from the HttpOnly cookie.
    """

    if refresh_token is None:
        raise BusinessRuleError(
            "Refresh token is missing."
        )

    user, access_token, new_refresh_token = (
        await service.refresh(refresh_token)
    )

    # --------------------------------------------------------
    # Replace access token
    # --------------------------------------------------------

    response.set_cookie(
        key=ACCESS_TOKEN_COOKIE,
        value=access_token,
        max_age=settings.access_token_expire_minutes * 60,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )

    # --------------------------------------------------------
    # Replace rotated refresh token
    # --------------------------------------------------------

    response.set_cookie(
        key=REFRESH_TOKEN_COOKIE,
        value=new_refresh_token,
        max_age=settings.refresh_token_expire_days * 24 * 60 * 60,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/auth",
    )

    return AuthResponse(
        user=UserResponse.model_validate(user),
        message="Token refreshed successfully.",
    )


# ============================================================
# Logout
# ============================================================

@router.post(
    "/logout",
)
async def logout(
    refresh_token: str | None = Cookie(
        default=None,
        alias=REFRESH_TOKEN_COOKIE,
    ),
    service: AuthService = Depends(get_auth_service),
) -> Response:
    """
    Logout the current user.

    The refresh token is read from the HttpOnly cookie,
    revoked in the database, and both authentication
    cookies are removed from the browser.
    """

    if refresh_token is not None:
        await service.logout(refresh_token)
        
    # Explicit response with valid HTTP status
    response = Response(
        status_code=status.HTTP_204_NO_CONTENT,
    )

    # --------------------------------------------------------
    # Remove access token cookie
    # --------------------------------------------------------

    response.delete_cookie(
        key=ACCESS_TOKEN_COOKIE,
        path="/",
    )

    # --------------------------------------------------------
    # Remove refresh token cookie
    # --------------------------------------------------------

    response.delete_cookie(
        key=REFRESH_TOKEN_COOKIE,
        path="/auth",
    )

    return response

# ============================================================
# Current authenticated user
# ============================================================

@router.get(
    "/me",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
)
async def get_me(
    current_user: AuthenticatedUser,
) -> UserResponse:
    """
    Return the currently authenticated user.

    Authentication is handled by get_current_user()
    through the access-token HttpOnly cookie.
    """

    return UserResponse.model_validate(current_user)

# ============================================================
# Forgot Password
# ============================================================

@router.post(
    "/forgot-password",
    status_code=status.HTTP_202_ACCEPTED,
)

async def forgot_password(
    payload: ForgotPasswordRequest,
    service: AuthService = Depends(get_auth_service),
) -> dict[str, str]:

    await service.forgot_password(email=payload.email,)

    return {
            "message": (
                "If the account exists, password reset "
                "instructions have been sent."
            )
        }
    
# ============================================================
# Reset Password
# ============================================================

@router.post(
    "/reset-password",
    status_code=status.HTTP_200_OK,
)
async def reset_password(
    payload: ResetPasswordRequest,
    service: AuthService = Depends(get_auth_service),
) -> dict[str, str]:

    await service.reset_password(payload)

    return {
        "message": "Password has been reset successfully."
    }
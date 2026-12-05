import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from core.config import settings
from cryptography.fernet import Fernet

# ============================================================
# Plant database password encryption
# ============================================================

_fernet = Fernet(settings.encryption_key)


def encrypt_password(password: str) -> str:
    """
    Encrypt a plant database password.

    This is reversible encryption because the application
    must later recover the database password to connect
    to the plant database.
    """
    return _fernet.encrypt(
        password.encode("utf-8")
    ).decode("utf-8")


def decrypt_password(encrypted_password: str) -> str:
    """
    Decrypt a plant database password.
    """
     
    return _fernet.decrypt(
        encrypted_password.encode("utf-8")
    ).decode("utf-8")


# ============================================================
# User password hashing - Argon2id
# ============================================================

_password_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    """
    Hash a user login password using Argon2id.

    The resulting hash contains the parameters and salt
    required for verification.
    """
    return _password_hasher.hash(password)


def verify_password(
    plain_password: str,
    password_hash: str,
) -> bool:
    """
    Verify a plain-text password against an Argon2id hash.
    """
    try:
        return _password_hasher.verify(
            password_hash,
            plain_password,
        )

    except (VerificationError, InvalidHashError):
        return False


# ============================================================
# Access token - JWT
# ============================================================

def create_access_token(
    user_id: int,
    role: str,
) -> str:
    """
    Create a short-lived JWT access token.

    The JWT is intended to be stored in an HttpOnly,
    Secure browser cookie.

    """

    now = datetime.now(UTC)

    expires_at = (
        now
        + timedelta(
            minutes=settings.access_token_expire_minutes
        )
    )

    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role,
        "iat": now,
        "exp": expires_at,
        "typ": "access",
    }

    return jwt.encode(
        payload,
        settings.jwt_secret_key.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )


def verify_access_token(
    token: str,
) ->  dict[str, Any] | None:
    """
    Verify the JWT signature and required claims.

    Returns the decoded payload when valid.
    
    Returns None when the token is invalid or expired.

    """

    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
            options={ # options lets you tweak or enforce validation rules during decoding.
                # In our case, we’re using the "require" key which means the decoded JWT must contain the claims exp, sub, and iat.
                # If any of these are missing, decoding will fail with an error.
                "require": [
                    "exp",
                    "sub",
                    "iat",
                ],
            },
        )

        if payload.get("typ") != "access":
            return None

        return payload

    except jwt.InvalidTokenError:
        return None


# ============================================================
# Refresh token - opaque random credential
# ============================================================

def generate_refresh_token() -> str:
    """
    Generate a cryptographically secure opaque refresh token.

    The raw token is returned only to the authentication
    layer so it can be placed into the HttpOnly cookie.

    The raw value is never stored in the database.

    """

    return secrets.token_urlsafe(64)


def hash_refresh_token(
    refresh_token: str,
) -> str:
    """
     Hash a refresh token before database storage.

    SHA-512 is appropriate because the refresh token is
    already generated using a cryptographically secure
    random generator and therefore has high entropy.

    The database stores only this hash, never the raw token.

    """

    return hashlib.sha512(
        refresh_token.encode("utf-8")
    ).hexdigest()

def generate_password_reset_token() -> str:
    """
    Generate a cryptographically secure password-reset token.
    """

    return secrets.token_urlsafe(64)


def hash_password_reset_token(
    token: str,
) -> str:
    """
    Hash a password-reset token before database storage.
    """

    return hashlib.sha512(
        token.encode("utf-8")
    ).hexdigest()
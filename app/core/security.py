"""Password hashing (Argon2id), JWT access tokens, refresh tokens and Fernet (agent.md 13.2, 13.3, 5.1)."""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.fernet import Fernet

from app.core.errors import unauthenticated
from app.core.timeutils import utcnow


@dataclass(frozen=True)
class Argon2Params:
    memory_cost_kib: int = 65536
    time_cost: int = 3
    parallelism: int = 4


def make_hasher(params: Argon2Params) -> PasswordHasher:
    return PasswordHasher(
        memory_cost=params.memory_cost_kib, time_cost=params.time_cost, parallelism=params.parallelism
    )


def hash_password(hasher: PasswordHasher, password: str) -> str:
    return hasher.hash(password)


def verify_password(hasher: PasswordHasher, stored_hash: str, password: str) -> bool:
    try:
        return hasher.verify(stored_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(hasher: PasswordHasher, stored_hash: str) -> bool:
    return hasher.check_needs_rehash(stored_hash)


def new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def create_access_token(
    secret: str, user_id: int, session_id: uuid.UUID, lifetime: timedelta, now: datetime | None = None
) -> str:
    issued = now or utcnow()
    claims: dict[str, Any] = {
        "sub": str(user_id),
        "sid": str(session_id),
        "type": "access",
        "iat": int(issued.timestamp()),
        "exp": int((issued + lifetime).timestamp()),
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(claims, secret, algorithm="HS256")


def decode_access_token(secret: str, token: str) -> dict[str, Any]:
    try:
        claims: dict[str, Any] = jwt.decode(
            token, secret, algorithms=["HS256"], options={"require": ["sub", "sid", "type", "exp", "jti"]}
        )
    except jwt.PyJWTError as exc:
        raise unauthenticated("Invalid or expired token") from exc
    if claims.get("type") != "access":
        raise unauthenticated("Invalid or expired token")
    return claims


def make_fernet(key: str) -> Fernet:
    return Fernet(key.encode())


def encrypt_secret(fernet: Fernet, plain: str) -> str:
    return fernet.encrypt(plain.encode()).decode()


def decrypt_secret(fernet: Fernet, token: str) -> str:
    return fernet.decrypt(token.encode()).decode()

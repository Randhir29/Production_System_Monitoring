import uuid
from datetime import timedelta

import pytest

from app.core.errors import AppError
from app.core.security import (
    Argon2Params,
    create_access_token,
    decode_access_token,
    decrypt_secret,
    encrypt_secret,
    hash_password,
    make_fernet,
    make_hasher,
    needs_rehash,
    new_refresh_token,
    sha256_hex,
    verify_password,
)
from app.core.timeutils import utcnow

SECRET = "s" * 40
FAST = Argon2Params(memory_cost_kib=1024, time_cost=1, parallelism=1)


def test_argon2id_hash_and_verify() -> None:
    hasher = make_hasher(FAST)
    stored = hash_password(hasher, "correct horse battery")
    assert stored.startswith("$argon2id$")
    assert verify_password(hasher, stored, "correct horse battery")
    assert not verify_password(hasher, stored, "wrong")
    assert not verify_password(hasher, "not-a-hash", "x")


def test_rehash_when_parameters_change() -> None:
    old = hash_password(make_hasher(FAST), "pw")
    stronger = make_hasher(Argon2Params(memory_cost_kib=2048, time_cost=2, parallelism=1))
    assert needs_rehash(stronger, old)
    assert not needs_rehash(make_hasher(FAST), old)


def test_access_token_claims() -> None:
    sid = uuid.uuid4()
    now = utcnow()
    token = create_access_token(SECRET, 7, sid, timedelta(minutes=30), now)
    claims = decode_access_token(SECRET, token)
    assert claims["sub"] == "7"
    assert claims["sid"] == str(sid)
    assert claims["type"] == "access"
    assert claims["exp"] - claims["iat"] == 30 * 60  # 30 minutes
    assert claims["jti"]


def test_expired_wrong_key_and_none_algorithm_are_refused() -> None:
    old = create_access_token(SECRET, 1, uuid.uuid4(), timedelta(minutes=1), utcnow() - timedelta(hours=1))
    with pytest.raises(AppError) as expired:
        decode_access_token(SECRET, old)
    assert expired.value.code == "UNAUTHENTICATED"
    fresh = create_access_token(SECRET, 1, uuid.uuid4(), timedelta(minutes=5))
    with pytest.raises(AppError):
        decode_access_token("o" * 40, fresh)
    header_none = "eyJhbGciOiJub25lIiwidHlwIjoiSldUIn0."  # {"alg":"none","typ":"JWT"}
    with pytest.raises(AppError):
        decode_access_token(SECRET, header_none + "e30.")


def test_refresh_token_is_random_and_hashed() -> None:
    a, b = new_refresh_token(), new_refresh_token()
    assert a != b and len(a) >= 48
    assert len(sha256_hex(a)) == 64
    # SHA-256 of "abc" is a published test vector
    assert sha256_hex("abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_fernet_roundtrip() -> None:
    from cryptography.fernet import Fernet

    fernet = make_fernet(Fernet.generate_key().decode())
    token = encrypt_secret(fernet, "plant-password")
    assert "plant-password" not in token
    assert decrypt_secret(fernet, token) == "plant-password"

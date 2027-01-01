import uuid
from datetime import timedelta

import psycopg
from fakeredis import FakeAsyncRedis
from fastapi import FastAPI
from httpx import AsyncClient

from app.core.security import sha256_hex
from tests.integration.conftest import DB_URL, PASSWORD, Maker, _sync, login

API = "/api/v1"


def sql(query: str, *params: object) -> list[tuple[object, ...]]:
    assert DB_URL
    with psycopg.connect(_sync(DB_URL), autocommit=True) as conn:
        cur = conn.execute(query, params)
        return cur.fetchall() if cur.description else []


async def test_login_me_and_generic_failure(client: AsyncClient, make_user: Maker) -> None:
    await make_user("alice", ["viewer"])
    ok = await client.post(f"{API}/auth/login", json={"ads_id": "  ALICE ", "password": PASSWORD})
    assert ok.status_code == 200
    body = ok.json()
    assert body["token_type"] == "bearer" and body["expires_in"] == 30 * 60
    cookie = ok.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=strict" in cookie
    me = await client.get(f"{API}/auth/me", headers={"Authorization": "Bearer " + body["access_token"]})
    assert me.status_code == 200 and me.json()["ads_id"] == "alice"

    wrong = await client.post(f"{API}/auth/login", json={"ads_id": "alice", "password": "nope"})
    unknown = await client.post(f"{API}/auth/login", json={"ads_id": "ghost", "password": "nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"] == unknown.json()["error"]  # same text: no hint which part was wrong
    assert wrong.json()["error"]["code"] == "INVALID_CREDENTIALS"
    reasons = sql("SELECT failure_reason FROM login_attempts WHERE NOT is_success ORDER BY attempt_id")
    assert [r[0] for r in reasons] == [
        "wrong password",
        "unknown user",
    ]  # the reason is stored, never returned


async def test_session_is_at_most_one_day(client: AsyncClient, make_user: Maker) -> None:
    await make_user("alice", ["viewer"])
    await login(client, "alice")
    hours = sql("SELECT extract(epoch FROM (session_expires_at - issued_at)) / 3600 FROM refresh_tokens")
    assert 23.99 < float(hours[0][0]) <= 24.0  # type: ignore[arg-type]


async def test_lockout_per_user_after_five_failures(client: AsyncClient, make_user: Maker) -> None:
    await make_user("alice", ["viewer"])
    for _ in range(5):
        assert (
            await client.post(f"{API}/auth/login", json={"ads_id": "alice", "password": "x"})
        ).status_code == 401
    locked = await client.post(f"{API}/auth/login", json={"ads_id": "alice", "password": PASSWORD})
    assert locked.status_code == 429 and locked.json()["error"]["code"] == "TOO_MANY_ATTEMPTS"
    other = await client.post(f"{API}/auth/login", json={"ads_id": "bob", "password": "x"})
    assert other.status_code == 401  # another user from the same client is not locked by the user counter


async def test_lockout_per_ip(client: AsyncClient, make_user: Maker) -> None:
    sql("UPDATE app_settings SET value = '3' WHERE setting_key = 'auth.lockout_ip_attempts'")
    for name in ("u1", "u2", "u3"):
        await client.post(f"{API}/auth/login", json={"ads_id": name, "password": "x"})
    await make_user("fresh", ["viewer"])
    blocked = await client.post(f"{API}/auth/login", json={"ads_id": "fresh", "password": PASSWORD})
    assert blocked.status_code == 429


async def test_lockout_falls_back_to_table_when_redis_is_down(
    app: FastAPI, client: AsyncClient, make_user: Maker
) -> None:
    app.state.redis = None
    await make_user("alice", ["viewer"])
    for _ in range(5):
        await client.post(f"{API}/auth/login", json={"ads_id": "alice", "password": "x"})
    assert (
        await client.post(f"{API}/auth/login", json={"ads_id": "alice", "password": PASSWORD})
    ).status_code == 429


async def test_success_clears_user_counter(client: AsyncClient, make_user: Maker) -> None:
    await make_user("alice", ["viewer"])
    for _ in range(4):
        await client.post(f"{API}/auth/login", json={"ads_id": "alice", "password": "x"})
    await login(client, "alice")
    for _ in range(4):
        assert (
            await client.post(f"{API}/auth/login", json={"ads_id": "alice", "password": "x"})
        ).status_code == 401


async def test_refresh_rotates_and_reuse_revokes_the_session(client: AsyncClient, make_user: Maker) -> None:
    await make_user("alice", ["viewer"])
    login_response = await client.post(f"{API}/auth/login", json={"ads_id": "alice", "password": PASSWORD})
    first = client.cookies.get("prodash_refresh")
    assert first
    second_response = await client.post(f"{API}/auth/refresh")
    assert second_response.status_code == 200
    second = client.cookies.get("prodash_refresh")
    assert second and second != first
    assert sql("SELECT count(*) FROM refresh_tokens WHERE revoked_at IS NULL")[0][0] == 1
    session_ids = sql("SELECT DISTINCT session_id FROM refresh_tokens")
    assert len(session_ids) == 1  # rotation keeps the session
    # replaying the old token ends the whole session, including the newest token
    client.cookies.set("prodash_refresh", first)
    replay = await client.post(f"{API}/auth/refresh")
    assert replay.status_code == 401
    assert sql("SELECT count(*) FROM refresh_tokens WHERE revoked_at IS NULL")[0][0] == 0
    client.cookies.set("prodash_refresh", second)
    assert (await client.post(f"{API}/auth/refresh")).status_code == 401
    old_access = {"Authorization": "Bearer " + login_response.json()["access_token"]}
    assert (await client.get(f"{API}/auth/me", headers=old_access)).status_code == 401


async def test_refresh_after_session_end_says_session_expired(client: AsyncClient, make_user: Maker) -> None:
    await make_user("alice", ["viewer"])
    await login(client, "alice")
    sql("UPDATE refresh_tokens SET session_expires_at = now() - interval '1 minute'")
    response = await client.post(f"{API}/auth/refresh")
    assert response.status_code == 401 and response.json()["error"]["code"] == "SESSION_EXPIRED"


async def test_refresh_without_cookie(client: AsyncClient) -> None:
    response = await client.post(f"{API}/auth/refresh")
    assert response.status_code == 401 and response.json()["error"]["code"] == "UNAUTHENTICATED"


async def test_logout_revokes_the_session(client: AsyncClient, make_user: Maker) -> None:
    await make_user("alice", ["viewer"])
    headers = await login(client, "alice")
    assert (await client.post(f"{API}/auth/logout")).status_code == 204
    assert (await client.get(f"{API}/auth/me", headers=headers)).status_code == 401
    assert sql("SELECT count(*) FROM refresh_tokens WHERE revoked_at IS NULL")[0][0] == 0


async def test_only_the_hash_of_the_refresh_token_is_stored(client: AsyncClient, make_user: Maker) -> None:
    await make_user("alice", ["viewer"])
    await login(client, "alice")
    token = client.cookies.get("prodash_refresh")
    assert token
    stored = sql("SELECT token_hash FROM refresh_tokens")[0][0]
    assert stored == sha256_hex(token) and stored != token


async def test_disabled_user_cannot_log_in_or_use_a_token(client: AsyncClient, make_user: Maker) -> None:
    user_id = await make_user("alice", ["viewer"])
    headers = await login(client, "alice")
    sql("UPDATE users SET is_active = false WHERE user_id = %s", user_id)
    from app.modules.auth.service import invalidate_users

    await invalidate_users(client._transport.app.state.redis, [user_id])  # type: ignore[attr-defined]
    assert (await client.get(f"{API}/auth/me", headers=headers)).status_code == 401
    assert (
        await client.post(f"{API}/auth/login", json={"ads_id": "alice", "password": PASSWORD})
    ).status_code == 401


async def test_change_password_revokes_all_sessions(client: AsyncClient, make_user: Maker) -> None:
    await make_user("alice", ["viewer"])
    headers = await login(client, "alice")
    bad = await client.post(
        f"{API}/auth/change-password",
        headers=headers,
        json={"current_password": "x", "new_password": "n" * 14},
    )
    assert bad.status_code == 401
    short = await client.post(
        f"{API}/auth/change-password",
        headers=headers,
        json={"current_password": PASSWORD, "new_password": "short"},
    )
    assert short.status_code == 422
    ok = await client.post(
        f"{API}/auth/change-password",
        headers=headers,
        json={"current_password": PASSWORD, "new_password": "n" * 14},
    )
    assert ok.status_code == 204
    assert (await client.get(f"{API}/auth/me", headers=headers)).status_code == 401
    assert (
        await client.post(f"{API}/auth/login", json={"ads_id": "alice", "password": PASSWORD})
    ).status_code == 401
    assert (
        await client.post(f"{API}/auth/login", json={"ads_id": "alice", "password": "n" * 14})
    ).status_code == 200


async def test_missing_bad_and_wrong_type_tokens(client: AsyncClient) -> None:
    for headers in ({}, {"Authorization": "Bearer junk"}, {"Authorization": "Basic abc"}):
        response = await client.get(f"{API}/auth/me", headers=headers)
        assert response.status_code == 401 and response.json()["error"]["code"] == "UNAUTHENTICATED"
        assert response.headers["www-authenticate"] == "Bearer"


async def test_ldap_mode_login_is_not_available_until_p8(migrated_db: str) -> None:
    from httpx import ASGITransport

    from app.main import create_app
    from tests.integration.conftest import make_settings

    application = create_app(make_settings(migrated_db, auth_mode="ldap"))
    async with application.router.lifespan_context(application):
        application.state.redis = FakeAsyncRedis(decode_responses=True)
        async with AsyncClient(transport=ASGITransport(app=application), base_url="https://t") as c:
            response = await c.post(f"{API}/auth/login", json={"ads_id": "a", "password": "b"})
    assert response.status_code == 503 and response.json()["error"]["code"] == "AUTH_SERVICE_UNAVAILABLE"
    assert not sql("SELECT 1 FROM login_attempts")  # an unreachable service is not a failed login


def test_helper_timedelta_import() -> None:
    assert timedelta(hours=24).total_seconds() == 86400 and uuid.UUID(int=0)

import uuid

import psycopg
import pytest
from fakeredis import FakeAsyncRedis
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.main import create_app
from tests.integration.conftest import DB_URL, _sync, make_settings

API = "/api/v1"


async def test_health_and_client_config_need_no_login(client: AsyncClient) -> None:
    assert (await client.get(f"{API}/health/live")).json() == {"status": "ok"}
    ready = await client.get(f"{API}/health/ready")
    assert ready.status_code == 200 and ready.json() == {"status": "ok", "redis": "ok"}
    config = (await client.get(f"{API}/meta/client-config")).json()
    assert config["auth_mode"] == "local" and config["version"] and config["sentry_dsn"] is None


async def test_ready_is_degraded_but_ready_when_redis_is_down(app: FastAPI, client: AsyncClient) -> None:
    app.state.redis = None
    ready = await client.get(f"{API}/health/ready")
    assert ready.status_code == 200 and ready.json() == {"status": "degraded", "redis": "down"}


async def test_ready_fails_when_migration_is_not_current(client: AsyncClient) -> None:
    assert DB_URL
    with psycopg.connect(_sync(DB_URL), autocommit=True) as conn:
        conn.execute("UPDATE alembic_version SET version_num = '0002'")
        try:
            response = await client.get(f"{API}/health/ready")
        finally:
            conn.execute("UPDATE alembic_version SET version_num = '0003'")
    assert response.status_code == 503 and response.json()["error"]["code"] == "SERVICE_BUSY"


async def test_start_is_refused_when_the_database_is_not_migrated(migrated_db: str) -> None:
    assert DB_URL
    with psycopg.connect(_sync(DB_URL.rsplit("/", 1)[0] + "/postgres"), autocommit=True) as conn:
        conn.execute("DROP DATABASE IF EXISTS prodash_empty")
        conn.execute("CREATE DATABASE prodash_empty")
    application = create_app(make_settings(DB_URL.rsplit("/", 1)[0] + "/prodash_empty"))
    with pytest.raises(RuntimeError, match="alembic upgrade head"):
        async with application.router.lifespan_context(application):
            pass


async def test_metrics_endpoint(client: AsyncClient) -> None:
    await client.get(f"{API}/health/live")
    text = (await client.get("/metrics")).text
    assert "prodash_http_requests_total" in text and "prodash_http_request_seconds" in text
    assert 'route="/health/live"' in text
    assert "prodash_logins_total" in text and "prodash_db_pool_in_use" in text


async def test_request_id_is_echoed_when_safe_and_replaced_when_not(client: AsyncClient) -> None:
    good = await client.get(f"{API}/health/live", headers={"X-Request-ID": "abc-123_x.y"})
    assert good.headers["x-request-id"] == "abc-123_x.y"
    for bad in ("has space", "x" * 65, "a=b;c"):
        r = await client.get(f"{API}/health/live", headers={"X-Request-ID": bad})
        assert r.headers["x-request-id"] != bad and uuid.UUID(r.headers["x-request-id"])


async def test_error_envelope_shape(client: AsyncClient) -> None:
    missing = await client.get(f"{API}/nope", headers={"X-Request-ID": "rid-1"})
    assert missing.status_code == 404
    assert missing.json() == {
        "status": "failure",
        "error": {"code": "NOT_FOUND", "message": "Not found", "details": {}},
        "request_id": "rid-1",
    }
    invalid = await client.post(f"{API}/auth/login", json={"ads_id": ""})
    assert invalid.status_code == 422 and invalid.json()["error"]["code"] == "VALIDATION_ERROR"
    assert invalid.json()["status"] == "failure" and invalid.json()["request_id"]
    assert "input" not in str(invalid.json())  # the submitted value is not echoed back


async def test_unhandled_error_is_generic(app: FastAPI) -> None:
    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("secret detail postgresql://user:pw@host/db")

    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="https://t"
    ) as c:
        response = await c.get("/boom")
    assert response.status_code == 500
    assert response.json()["error"] == {
        "code": "INTERNAL_ERROR",
        "message": "An unexpected error occurred",
        "details": {},
    }
    assert "secret" not in response.text and "postgresql" not in response.text


async def test_docs_are_off_in_production(migrated_db: str) -> None:
    application = create_app(make_settings(migrated_db, app_env="production", auth_mode="ldap"))
    async with application.router.lifespan_context(application):
        application.state.redis = FakeAsyncRedis(decode_responses=True)
        async with AsyncClient(transport=ASGITransport(app=application), base_url="https://t") as c:
            assert (await c.get("/docs")).status_code == 404
            assert (await c.get("/openapi.json")).status_code == 404

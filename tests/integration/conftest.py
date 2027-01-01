"""Integration fixtures: a real PostgreSQL (TEST_DATABASE_URL) migrated to head, and the app on top of it.

Redis is fakeredis unless TEST_REDIS_URL names a real server (CI uses a service container).
"""

import os
from collections.abc import AsyncIterator, Callable
from typing import Any

import psycopg
import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from fakeredis import FakeAsyncRedis
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, TechConfig
from app.core.redis import make_redis
from app.core.security import Argon2Params, make_hasher
from app.main import create_app
from app.modules.auth import service as auth_service

DB_URL = os.environ.get("TEST_DATABASE_URL")
PASSWORD = "correct-horse-battery"
DATA_TABLES = "user_scopes, user_roles, refresh_tokens, login_attempts, audit_log, config_imports, plants, regions, zones"
SNAPSHOT_TABLES = ("role_permissions", "role_menus", "app_settings", "app_setting_history")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "integration" in str(item.path):
            item.add_marker(pytest.mark.integration)
            if not DB_URL:
                item.add_marker(pytest.mark.skip(reason="TEST_DATABASE_URL is not set"))


def _sync(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://")


@pytest.fixture(scope="session")
def migrated_db() -> str:
    assert DB_URL
    os.environ["CENTRAL_DATABASE_URL"] = DB_URL
    config = Config("alembic.ini")
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    with psycopg.connect(_sync(DB_URL), autocommit=True) as conn:
        for table in SNAPSHOT_TABLES:
            conn.execute(f"DROP TABLE IF EXISTS _snap_{table}")
            conn.execute(f"CREATE TABLE _snap_{table} AS SELECT * FROM {table}")
    return DB_URL


@pytest.fixture(autouse=True)
def clean_db(migrated_db: str) -> None:
    """Empty the data tables and put the seeded tables back before every test."""
    with psycopg.connect(_sync(migrated_db), autocommit=True) as conn:
        # users are deleted, not truncated: TRUNCATE ... CASCADE would also empty roles and the other seeds
        conn.execute(f"TRUNCATE {DATA_TABLES} RESTART IDENTITY CASCADE")
        conn.execute("DELETE FROM users")
        conn.execute("ALTER TABLE users ALTER COLUMN user_id RESTART WITH 1")
        conn.execute("TRUNCATE " + ", ".join(SNAPSHOT_TABLES))
        for table in SNAPSHOT_TABLES:
            conn.execute(f"INSERT INTO {table} SELECT * FROM _snap_{table}")


def make_settings(db_url: str, **changes: Any) -> Settings:
    values: dict[str, Any] = {
        "app_env": "test",
        "auth_mode": "local",
        "central_database_url": db_url,
        "redis_url": os.environ.get("TEST_REDIS_URL", "redis://localhost:1/0"),
        "jwt_secret_key": "j" * 40,
        "fernet_key": Fernet.generate_key().decode(),
        "prodash_config": "does-not-exist.toml",
    }
    values.update(changes)
    settings = Settings(_env_file=None, **values)
    settings.tech = TechConfig(argon2=Argon2Params(memory_cost_kib=1024, time_cost=1, parallelism=1))
    return settings


@pytest_asyncio.fixture
async def app(migrated_db: str) -> AsyncIterator[FastAPI]:
    application = create_app(make_settings(migrated_db))
    async with application.router.lifespan_context(application):
        if "TEST_REDIS_URL" in os.environ:
            application.state.redis = make_redis(os.environ["TEST_REDIS_URL"])
            await application.state.redis.flushdb()
        else:
            application.state.redis = FakeAsyncRedis(decode_responses=True)
        yield application


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    # https so that the Secure refresh cookie is sent back
    async with AsyncClient(transport=ASGITransport(app=app), base_url="https://testserver") as c:
        yield c


@pytest_asyncio.fixture
async def session(app: FastAPI) -> AsyncIterator[AsyncSession]:
    async with app.state.sessionmaker() as s:
        yield s


Maker = Callable[..., Any]


@pytest_asyncio.fixture
async def make_user(app: FastAPI, session: AsyncSession) -> Maker:
    hasher = make_hasher(Argon2Params(memory_cost_kib=1024, time_cost=1, parallelism=1))

    async def make(
        ads_id: str, roles: list[str], scopes: list[tuple[str, str | None, str | None]] | None = None
    ) -> int:
        return await auth_service.create_user_direct(
            session,
            hasher,
            ads_id=ads_id,
            password=PASSWORD,
            roles=roles,
            scopes=scopes or [],
            full_name=ads_id,
        )

    return make


@pytest_asyncio.fixture
async def masters(session: AsyncSession) -> None:
    """Zone Z1 with plants P1, P2 and zone Z2 with plant P3 (inactive, no connection details)."""
    from app.modules.masters.service import create_test_master

    await create_test_master(session, "Z1", "Region One", "P1", "Plant One")
    await create_test_master(session, "Z1", "Region One", "P2", "Plant Two")
    await create_test_master(session, "Z2", "Region Two", "P3", "Plant Three")
    await session.commit()


async def login(client: AsyncClient, ads_id: str, password: str = PASSWORD) -> dict[str, str]:
    response = await client.post("/api/v1/auth/login", json={"ads_id": ads_id, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["access_token"]}

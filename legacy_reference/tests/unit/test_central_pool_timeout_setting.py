"""R-03: CENTRAL_DB_POOL_TIMEOUT_S is validated and reaches the central engine only (agent.md §7.5)."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from app.core import db
from app.core.config import Settings
from app.core.db import PlantDatabases, create_central_engine


def _settings(**kw: Any) -> Settings:
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        central_database_url="mysql+aiomysql://u:p@h/d",
        jwt_secret_key="k" * 40,
        **kw,
    )


def test_default_is_ten_seconds_and_shorter_than_the_old_sqlalchemy_default() -> None:
    assert _settings().central_db_pool_timeout_s == 10  # SQLAlchemy's own default is 30


@pytest.mark.parametrize("value", [0, -1, -30])
def test_non_positive_values_are_rejected(value: int) -> None:
    with pytest.raises(ValidationError):
        _settings(central_db_pool_timeout_s=value)


def test_value_can_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CENTRAL_DB_POOL_TIMEOUT_S", "7")
    assert _settings().central_db_pool_timeout_s == 7


async def test_the_central_engine_is_built_with_the_configured_timeout() -> None:
    engine = create_central_engine(_settings(central_db_pool_timeout_s=3))
    try:
        assert engine.sync_engine.pool._timeout == 3  # type: ignore[attr-defined]
    finally:
        await engine.dispose()


def test_the_value_is_passed_to_engine_construction(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}
    real = db.create_async_engine

    def spy(url: Any, **kwargs: Any) -> Any:
        captured.update(kwargs)
        return real(url, **kwargs)

    monkeypatch.setattr(db, "create_async_engine", spy)
    create_central_engine(_settings(central_db_pool_timeout_s=4))
    assert captured["pool_timeout"] == 4
    # pool size and overflow are untouched by this setting
    assert captured["pool_size"] == 5 and captured["max_overflow"] == 10


async def test_plant_engines_do_not_use_the_central_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: list[dict[str, Any]] = []
    real = db.create_async_engine

    def spy(url: Any, **kwargs: Any) -> Any:
        captured.append(kwargs)
        return real(url, **kwargs)

    monkeypatch.setattr(db, "create_async_engine", spy)
    dbs = PlantDatabases(_settings(central_db_pool_timeout_s=2))
    entry = await dbs._acquire_entry(("10.0.0.1", 5432, "ccc", "ro"), "pw", 3600)
    await dbs._release_entry(entry)
    await dbs.dispose()
    assert "pool_timeout" not in captured[0]

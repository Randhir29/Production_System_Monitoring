"""P2-04: a changed plant password replaces the cached engine; nothing is disposed under a live request.

Engines are fakes (no database). One test builds real, lazy engines to check the URL they carry.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import pytest
from sqlalchemy.exc import OperationalError

from app.core.db import PlantDatabases
from tests.unit.test_hardening import FakeEnginePlantDatabases, _settings

OLD, NEW = "old-password-S3CRET", "new-password-R0TATED"


def _target(n: int = 1, password: str = OLD) -> dict[str, Any]:
    return {"host": f"10.0.0.{n}", "port": 5432, "dbname": "ccc", "user": "ro", "password": password}


async def _use(dbs: PlantDatabases, **target: Any) -> None:
    async with dbs.session(**target):
        pass


async def test_unchanged_credentials_reuse_the_engine() -> None:
    dbs = FakeEnginePlantDatabases(_settings())
    for _ in range(3):
        await _use(dbs, **_target())
    assert len(dbs.engines) == 1 and dbs.engines[0].disposed == 0


async def test_rotated_password_builds_a_new_engine_and_disposes_the_old_one() -> None:
    dbs = FakeEnginePlantDatabases(_settings())
    await _use(dbs, **_target(password=OLD))
    await _use(dbs, **_target(password=NEW))
    assert len(dbs.engines) == 2
    assert dbs.engines[0].disposed == 1 and dbs.engines[1].disposed == 0
    assert len(dbs._entries) == 1
    await _use(dbs, **_target(password=NEW))  # and the new engine is then reused
    assert len(dbs.engines) == 2


async def test_rotating_one_plant_leaves_the_others_alone() -> None:
    dbs = FakeEnginePlantDatabases(_settings())
    await _use(dbs, **_target(1, OLD))
    await _use(dbs, **_target(2, OLD))
    await _use(dbs, **_target(1, NEW))
    assert [e.disposed for e in dbs.engines] == [1, 0, 0]  # plant 1 old, plant 2, plant 1 new
    assert len(dbs._entries) == 2


async def test_a_running_session_keeps_its_engine_until_it_finishes() -> None:
    dbs = FakeEnginePlantDatabases(_settings())
    async with dbs.session(**_target(password=OLD)):
        await _use(dbs, **_target(password=NEW))  # rotation happens while the old session is open
        assert dbs.engines[0].disposed == 0  # not disposed under the live request
        assert len(dbs.engines) == 2
    assert dbs.engines[0].disposed == 1  # disposed as soon as the last user lets go


async def test_concurrent_requests_after_a_rotation_create_one_engine() -> None:
    dbs = FakeEnginePlantDatabases(_settings(plant_max_concurrency=20))
    await _use(dbs, **_target(password=OLD))
    await asyncio.gather(*[_use(dbs, **_target(password=NEW)) for _ in range(10)])
    assert len(dbs.engines) == 2 and dbs.engines[0].disposed == 1
    assert all(entry.leases == 0 for entry in dbs._entries.values())


async def test_eviction_and_invalidate_also_wait_for_live_sessions() -> None:
    dbs = FakeEnginePlantDatabases(_settings(plant_engine_cache_max=1))
    async with dbs.session(**_target(1)):
        await _use(dbs, **_target(2))  # cache holds 1 plant: plant 1 is evicted while in use
        assert dbs.engines[0].disposed == 0
    assert dbs.engines[0].disposed == 1

    async with dbs.session(**_target(2)):
        await dbs.invalidate("10.0.0.2", 5432, "ccc", "ro")
        assert dbs.engines[1].disposed == 0
    assert dbs.engines[1].disposed == 1


async def test_leases_are_returned_on_errors() -> None:
    dbs = FakeEnginePlantDatabases(_settings())
    with pytest.raises(RuntimeError):
        async with dbs.session(**_target()):
            raise RuntimeError("query failed")
    failing = FakeEnginePlantDatabases(_settings(), fail_connect=True)
    with pytest.raises(ConnectionRefusedError):
        await _use(failing, **_target())
    for db in (dbs, failing):
        assert all(entry.leases == 0 for entry in db._entries.values())


async def test_a_failing_dispose_does_not_break_the_request(caplog: pytest.LogCaptureFixture) -> None:
    dbs = FakeEnginePlantDatabases(_settings())

    async def broken() -> None:
        raise OperationalError("x", {}, Exception("boom"))

    await _use(dbs, **_target(password=OLD))
    dbs.engines[0].dispose = broken  # type: ignore[method-assign]
    with caplog.at_level(logging.WARNING, logger="prodash.core.db"):
        await _use(dbs, **_target(password=NEW))  # still succeeds
    assert any("dispose failed" in r.getMessage() for r in caplog.records)


async def test_passwords_never_reach_logs_reprs_or_the_cache_key(caplog: pytest.LogCaptureFixture) -> None:
    dbs = FakeEnginePlantDatabases(_settings())
    with caplog.at_level(logging.DEBUG, logger="prodash.core.db"):
        await _use(dbs, **_target(password=OLD))
        await _use(dbs, **_target(password=NEW))
    everything = " ".join(r.getMessage() for r in caplog.records)
    entry = next(iter(dbs._entries.values()))
    shown = everything + repr(entry) + repr(list(dbs._entries)) + str(dbs._bootstrapped)
    assert OLD not in shown and NEW not in shown
    assert "credentials changed" in everything  # the rotation itself is logged, without the secret
    assert entry.fingerprint and NEW not in entry.fingerprint and entry.fingerprint not in repr(entry)


async def test_real_engines_carry_the_current_password_only() -> None:
    dbs = PlantDatabases(_settings())
    first = await dbs._acquire_entry(("10.0.0.1", 5432, "ccc", "ro"), OLD, 3600)
    await dbs._release_entry(first)
    second = await dbs._acquire_entry(("10.0.0.1", 5432, "ccc", "ro"), NEW, 3600)
    await dbs._release_entry(second)
    assert first.engine is not second.engine
    assert first.engine.url.password == OLD and second.engine.url.password == NEW
    assert first.retired and not second.retired
    await dbs.dispose()

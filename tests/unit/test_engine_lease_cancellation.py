"""R-01: an engine lease is either handed to the caller or given back, even when the task is cancelled.

Engines are fakes whose ``dispose()`` waits on a gate, so a test can cancel a task at the exact
await point where the leak was reproduced (disposing a superseded engine inside
``_acquire_entry``) and then let the disposal finish.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import pytest

from app.core.db import PlantDatabases, _PlantEntry
from tests.unit.test_hardening import FakeEnginePlantDatabases, FakeSession, _settings

OLD, NEW = "old-pw", "new-pw"
KEY = ("10.0.0.1", 5432, "ccc", "ro")


class GatedEngine:
    """dispose() blocks until the gate opens; ``started`` shows that it has been entered."""

    def __init__(self, gate: asyncio.Event, error: Exception | None = None) -> None:
        self.gate = gate
        self.error = error
        self.started = asyncio.Event()
        self.disposed = 0

    async def dispose(self) -> None:
        self.started.set()
        await self.gate.wait()
        self.disposed += 1
        if self.error is not None:
            raise self.error


class GatedDbs(FakeEnginePlantDatabases):
    def __init__(self, error: Exception | None = None, **settings: Any) -> None:
        super().__init__(_settings(**settings))
        self.gate = asyncio.Event()
        self.error = error
        self.gated: list[GatedEngine] = []

    def _create_entry(self, url: Any) -> _PlantEntry:
        engine = GatedEngine(self.gate, self.error)
        self.gated.append(engine)
        return _PlantEntry(
            engine=engine,  # type: ignore[arg-type]
            sessions=lambda: FakeSession(self.tracker, self.fail_connect),  # type: ignore[arg-type,return-value]
            semaphore=asyncio.Semaphore(self._settings.plant_max_concurrency),
        )


def _target(password: str, n: int = 1) -> dict[str, Any]:
    return {"host": f"10.0.0.{n}", "port": 5432, "dbname": "ccc", "user": "ro", "password": password}


async def _settle() -> None:
    for _ in range(10):
        await asyncio.sleep(0)


async def _use(dbs: PlantDatabases, password: str, n: int = 1) -> None:
    async with dbs.session(**_target(password, n)):
        pass


async def _cancel(task: asyncio.Task[Any]) -> None:
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert task.cancelled()  # cancellation is propagated, not swallowed


async def test_cancel_while_disposing_the_old_engine_returns_the_lease_and_still_disposes() -> None:
    dbs = GatedDbs()
    dbs.gate.set()
    await _use(dbs, OLD)
    dbs.gate.clear()

    task = asyncio.create_task(dbs._acquire_entry(KEY, NEW, 3600))  # rotation
    await dbs.gated[0].started.wait()  # now inside the shielded dispose of the old engine
    await _cancel(task)

    assert dbs._entries[KEY].leases == 0  # the new entry's lease was given back
    assert dbs.gated[0].disposed == 0  # the old engine is still being disposed ...
    dbs.gate.set()
    await _settle()
    assert dbs.gated[0].disposed == 1  # ... and the disposal finished although the caller was cancelled
    await _use(dbs, NEW)
    assert len(dbs.gated) == 2  # the new engine is reused, not rebuilt


async def test_cancel_with_several_superseded_engines_disposes_all_of_them() -> None:
    dbs = GatedDbs(plant_engine_ttl_s=60)
    dbs.gate.set()
    await _use(dbs, OLD, 1)
    await _use(dbs, OLD, 2)
    dbs.gate.clear()
    dbs._entries[("10.0.0.1", 5432, "ccc", "ro")].created_at -= 3600  # plant 1 expired

    task = asyncio.create_task(dbs._acquire_entry(("10.0.0.2", 5432, "ccc", "ro"), NEW, 60))
    await dbs.gated[0].started.wait()
    await _cancel(task)
    dbs.gate.set()
    await _settle()

    assert [e.disposed for e in dbs.gated[:2]] == [1, 1]  # expired plant 1 and rotated plant 2
    assert all(entry.leases == 0 for entry in dbs._entries.values())


async def test_cancel_while_waiting_for_the_plant_slot_returns_the_lease() -> None:
    dbs = GatedDbs(plant_max_concurrency=1)
    dbs.gate.set()
    release_holder = asyncio.Event()

    async def holder() -> None:
        async with dbs.session(**_target(OLD)):
            await release_holder.wait()

    holder_task = asyncio.create_task(holder())
    await _settle()
    waiter = asyncio.create_task(_use(dbs, OLD))
    await _settle()
    entry = dbs._entries[KEY]
    assert entry.leases == 2  # holder + the waiter queued on the semaphore
    await _cancel(waiter)
    assert entry.leases == 1
    release_holder.set()
    await holder_task
    assert entry.leases == 0


async def test_cancel_while_the_last_session_disposes_a_retired_engine() -> None:
    dbs = GatedDbs()
    dbs.gate.set()
    leave = asyncio.Event()

    async def long_session() -> None:
        async with dbs.session(**_target(OLD)):
            await leave.wait()

    task = asyncio.create_task(long_session())
    await _settle()
    await _use(dbs, NEW)  # rotation while the old session is still running
    assert dbs.gated[0].disposed == 0 and len(dbs._retiring) == 1

    dbs.gate.clear()
    leave.set()
    await dbs.gated[0].started.wait()  # the session ended; dispose of the retired engine began
    await _cancel(task)
    dbs.gate.set()
    await _settle()
    assert dbs.gated[0].disposed == 1 and not dbs._retiring


async def test_shutdown_disposes_engines_still_held_by_running_requests() -> None:
    dbs = GatedDbs()
    dbs.gate.set()
    leave = asyncio.Event()

    async def long_session() -> None:
        async with dbs.session(**_target(OLD)):
            await leave.wait()

    task = asyncio.create_task(long_session())
    await _settle()
    await _use(dbs, NEW)  # old engine is retired but leased; the new one is cached
    await dbs.dispose()
    assert [e.disposed for e in dbs.gated] == [1, 1] and not dbs._entries and not dbs._retiring
    leave.set()
    await task
    assert [e.disposed for e in dbs.gated] == [1, 1]  # the late release does not dispose again
    await dbs.dispose()
    assert [e.disposed for e in dbs.gated] == [1, 1]


async def test_cancel_during_invalidate_still_disposes_the_engine() -> None:
    dbs = GatedDbs()
    dbs.gate.set()
    await _use(dbs, OLD)
    dbs.gate.clear()
    task = asyncio.create_task(dbs.invalidate(*KEY))
    await dbs.gated[0].started.wait()
    await _cancel(task)
    dbs.gate.set()
    await _settle()
    assert dbs.gated[0].disposed == 1 and not dbs._entries


async def test_an_engine_that_fails_to_dispose_is_logged_and_not_stranded(
    caplog: pytest.LogCaptureFixture,
) -> None:
    dbs = GatedDbs(error=OSError("boom"))
    dbs.gate.set()
    await _use(dbs, OLD)
    with caplog.at_level(logging.WARNING, logger="prodash.core.db"):
        await _use(dbs, NEW)  # the old engine's dispose raises OSError
    assert dbs.gated[0].disposed == 1 and dbs.gated[0].started.is_set()
    assert any("dispose failed error=OSError" in r.getMessage() for r in caplog.records)
    assert not dbs._retiring and len(dbs._entries) == 1
    await dbs.dispose()
    assert dbs.gated[0].disposed == 1  # never retried or double-counted


async def test_a_failure_while_creating_an_engine_leaves_no_lease_and_no_lock() -> None:
    dbs = GatedDbs()
    dbs.gate.set()
    real = dbs._create_entry

    def failing(url: Any) -> _PlantEntry:
        raise RuntimeError("cannot build engine")

    dbs._create_entry = failing  # type: ignore[method-assign]
    with pytest.raises(RuntimeError):
        await _use(dbs, OLD)
    assert not dbs._entries
    dbs._create_entry = real  # type: ignore[method-assign]
    await _use(dbs, OLD)  # the lock was released: the next request works
    assert dbs._entries[KEY].leases == 0


async def test_a_connection_error_returns_the_lease() -> None:
    dbs = GatedDbs()
    dbs.gate.set()
    dbs.fail_connect = True
    with pytest.raises(ConnectionRefusedError):
        await _use(dbs, OLD)
    assert dbs._entries[KEY].leases == 0

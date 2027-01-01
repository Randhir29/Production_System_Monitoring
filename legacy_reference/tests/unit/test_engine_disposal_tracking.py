"""L-1 / L-2: disposal tasks are tracked and awaited at shutdown; one failing engine never stops the rest."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import pytest
from sqlalchemy.exc import OperationalError

from app.core.db import _PlantEntry
from tests.unit.test_engine_lease_cancellation import KEY, NEW, OLD, _cancel, _settle, _target, _use
from tests.unit.test_hardening import FakeEnginePlantDatabases, FakeSession, _settings


class ScriptedEngine:
    """dispose() optionally waits for ``gate`` and then raises the next scripted error (None = succeed)."""

    def __init__(
        self, gate: asyncio.Event | None = None, errors: list[Exception | None] | None = None
    ) -> None:
        self.gate = gate
        self.errors = list(errors or [])
        self.calls = 0
        self.started = asyncio.Event()

    async def dispose(self) -> None:
        self.calls += 1
        self.started.set()
        if self.gate is not None:
            await self.gate.wait()
        if self.errors:
            error = self.errors.pop(0)
            if error is not None:
                raise error


class ScriptedDbs(FakeEnginePlantDatabases):
    def __init__(self, plan: dict[int, ScriptedEngine] | None = None, **settings: Any) -> None:
        super().__init__(_settings(**settings))
        self.plan = plan or {}
        self.made: list[ScriptedEngine] = []

    def _create_entry(self, url: Any) -> _PlantEntry:
        engine = self.plan.get(len(self.made)) or ScriptedEngine()
        self.made.append(engine)
        return _PlantEntry(
            engine=engine,  # type: ignore[arg-type]
            sessions=lambda: FakeSession(self.tracker, False),  # type: ignore[arg-type,return-value]
            semaphore=asyncio.Semaphore(self._settings.plant_max_concurrency),
        )


async def _rotate_and_cancel(dbs: ScriptedDbs) -> None:
    """Leave the old engine's disposal running in the background after its caller was cancelled."""
    await _use(dbs, OLD)
    task = asyncio.create_task(dbs._acquire_entry(KEY, NEW, 3600))
    await dbs.made[0].started.wait()
    await _cancel(task)


def _quiet(dbs: ScriptedDbs) -> bool:
    return not dbs._disposals and not dbs._retiring and not any(e.disposing for e in dbs._entries.values())


# ---- L-1: shutdown waits for disposals that are already running ---------------------------------


async def test_shutdown_waits_for_a_disposal_started_by_a_cancelled_rotation() -> None:
    gate = asyncio.Event()
    dbs = ScriptedDbs({0: ScriptedEngine(gate)})
    await _rotate_and_cancel(dbs)
    assert len(dbs._disposals) == 1  # the task is strongly referenced although its caller is gone

    shutdown = asyncio.create_task(dbs.dispose())
    await _settle()
    assert not shutdown.done()  # before the fix it returned here, leaving the old engine mid-dispose
    gate.set()
    await asyncio.wait_for(shutdown, 2)
    assert [e.calls for e in dbs.made] == [1, 1]
    assert _quiet(dbs) and not dbs._entries


async def test_tracking_set_is_cleaned_up_when_tasks_finish() -> None:
    dbs = ScriptedDbs()
    await _use(dbs, OLD)
    await _use(dbs, NEW)  # rotation: old engine disposed through a tracked task
    await _settle()
    assert dbs.made[0].calls == 1 and not dbs._disposals


async def test_repeated_and_concurrent_shutdown_calls_are_safe() -> None:
    gate = asyncio.Event()
    dbs = ScriptedDbs({0: ScriptedEngine(gate)})
    await _rotate_and_cancel(dbs)
    first = asyncio.create_task(dbs.dispose())
    second = asyncio.create_task(dbs.dispose())
    await _settle()
    assert not first.done() and not second.done()
    gate.set()
    await asyncio.wait_for(asyncio.gather(first, second), 2)
    await asyncio.wait_for(dbs.dispose(), 1)  # a third call has nothing left to do
    assert [e.calls for e in dbs.made] == [1, 1]  # each engine disposed exactly once
    assert _quiet(dbs)


async def test_cancelling_the_shutdown_caller_does_not_cancel_the_disposal() -> None:
    gate = asyncio.Event()
    dbs = ScriptedDbs({0: ScriptedEngine(gate)})
    await _rotate_and_cancel(dbs)
    shutdown = asyncio.create_task(dbs.dispose())
    await _settle()
    await _cancel(shutdown)  # CancelledError is propagated, not swallowed
    gate.set()
    await _settle()
    assert dbs.made[0].calls == 1 and not dbs._disposals  # the disposal still ran to completion


async def test_shutdown_overlapping_release_acquire_and_invalidate_does_not_deadlock() -> None:
    dbs = ScriptedDbs()
    leave = asyncio.Event()

    async def holder() -> None:
        async with dbs.session(**_target(OLD)):
            await leave.wait()

    held = asyncio.create_task(holder())
    await _settle()
    await _use(dbs, NEW)  # old engine is retired but leased
    shutdown = asyncio.create_task(dbs.dispose())
    invalidate = asyncio.create_task(dbs.invalidate(*KEY))
    acquire = asyncio.create_task(_use(dbs, NEW, 2))
    leave.set()  # the holder releases while shutdown runs
    await asyncio.wait_for(asyncio.gather(held, shutdown, invalidate, acquire), 3)
    await asyncio.wait_for(dbs.dispose(), 1)
    assert all(e.calls == 1 for e in dbs.made)  # nothing disposed twice, nothing left behind
    assert _quiet(dbs) and not dbs._entries


# ---- L-2: one failing engine does not stop the others -------------------------------------------


async def _expire_three_and_acquire_a_fourth(dbs: ScriptedDbs) -> None:
    for n in (1, 2, 3):
        await _use(dbs, OLD, n)
    for entry in dbs._entries.values():
        entry.created_at -= 3600  # all three expire in the next acquire: one batch of three
    await _use(dbs, OLD, 4)


async def test_a_runtime_error_on_the_first_engine_does_not_stop_the_batch(
    caplog: pytest.LogCaptureFixture,
) -> None:
    dbs = ScriptedDbs({0: ScriptedEngine(errors=[RuntimeError("driver bug")])}, plant_engine_ttl_s=60)
    with caplog.at_level(logging.WARNING, logger="prodash.core.db"):
        await _expire_three_and_acquire_a_fourth(dbs)  # the request itself succeeds
    assert [e.calls for e in dbs.made[:3]] == [1, 1, 1]  # engines 2 and 3 still got their disposal
    assert dbs.undisposed_engines == 1
    failed = next(iter(dbs._failed))
    assert (
        failed.dispose_failed and not failed.disposed and failed.host == "10.0.0.1" and failed.dbname == "ccc"
    )
    messages = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert any("unexpectedly error=RuntimeError host=10.0.0.1 db=ccc" in m for m in messages)
    assert "driver bug" not in " ".join(r.getMessage() for r in caplog.records)  # type only, never the text


async def test_several_failures_are_all_recorded_and_the_rest_disposed() -> None:
    plan = {0: ScriptedEngine(errors=[RuntimeError("a")]), 2: ScriptedEngine(errors=[ValueError("b")])}
    dbs = ScriptedDbs(plan, plant_engine_ttl_s=60)
    await _expire_three_and_acquire_a_fourth(dbs)
    assert [e.calls for e in dbs.made[:3]] == [1, 1, 1]
    assert dbs.undisposed_engines == 2 and {e.host for e in dbs._failed} == {"10.0.0.1", "10.0.0.3"}
    assert dbs.made[1] is not None and not any(e.engine is dbs.made[1] for e in dbs._failed)
    assert not dbs._disposals and not dbs._retiring


async def test_shutdown_retries_a_failed_engine_once_and_reports_leftovers(
    caplog: pytest.LogCaptureFixture,
) -> None:
    dbs = ScriptedDbs({0: ScriptedEngine(errors=[RuntimeError("x"), None])}, plant_engine_ttl_s=60)
    await _expire_three_and_acquire_a_fourth(dbs)
    assert dbs.undisposed_engines == 1
    await dbs.dispose()  # the retry succeeds
    assert dbs.undisposed_engines == 0 and dbs.made[0].calls == 2

    stubborn = ScriptedDbs({0: ScriptedEngine(errors=[RuntimeError("x")] * 3)}, plant_engine_ttl_s=60)
    await _expire_three_and_acquire_a_fourth(stubborn)
    with caplog.at_level(logging.ERROR, logger="prodash.core.db"):
        await stubborn.dispose()  # retry fails again: reported, not hidden
    assert stubborn.undisposed_engines == 1
    assert any("shutdown: 1 plant engine(s) could not be disposed" in r.getMessage() for r in caplog.records)
    assert stubborn.made[0].calls == 2  # one retry, not a loop


async def test_expected_errors_stay_warnings_and_count_as_disposed(caplog: pytest.LogCaptureFixture) -> None:
    errors: list[Exception | None] = [OSError("closed"), OperationalError("x", {}, Exception("y"))]
    dbs = ScriptedDbs(
        {0: ScriptedEngine(errors=errors[:1]), 1: ScriptedEngine(errors=errors[1:])}, plant_engine_ttl_s=60
    )
    with caplog.at_level(logging.WARNING, logger="prodash.core.db"):
        await _expire_three_and_acquire_a_fourth(dbs)
    assert dbs.undisposed_engines == 0 and all(e.calls == 1 for e in dbs.made[:3])
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any("dispose failed error=OSError host=10.0.0.1 db=ccc" in w for w in warnings)
    assert any("dispose failed error=OperationalError" in w for w in warnings)
    await dbs.dispose()
    assert dbs.made[0].calls == 1  # not retried: it counted as disposed


async def test_a_disposal_failure_never_leaks_a_lease_or_a_password(caplog: pytest.LogCaptureFixture) -> None:
    dbs = ScriptedDbs({0: ScriptedEngine(errors=[RuntimeError("password=hunter2")])})
    with caplog.at_level(logging.DEBUG, logger="prodash.core.db"):
        await _use(dbs, OLD)
        await _use(dbs, NEW)  # rotation: the old engine's dispose fails unexpectedly
    assert all(entry.leases == 0 for entry in dbs._entries.values())
    text = " ".join(r.getMessage() for r in caplog.records)
    assert OLD not in text and NEW not in text and "hunter2" not in text
    assert repr(next(iter(dbs._failed))).count(OLD) == 0

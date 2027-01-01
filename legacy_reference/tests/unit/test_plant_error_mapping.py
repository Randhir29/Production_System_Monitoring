"""H-1: PostgreSQL statement timeouts and read-only violations get their own, accurate mapping.

The driver errors are real psycopg exception classes wrapped the way SQLAlchemy wraps them; no
database is involved, so this checks the mapping rules, not real PostgreSQL behaviour.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg import errors as pg
from sqlalchemy import text
from sqlalchemy.exc import DataError, InterfaceError, InternalError, OperationalError, ProgrammingError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.db import PlantDatabases, _PlantEntry
from app.core.errors import AppError, PlantQueryError, PlantUnreachable
from app.services.plant_access import PlantAccess
from tests.unit.fakes import FakePlantDatabases, FakePlantSession
from tests.unit.test_hardening import _settings
from tests.unit.test_plant_access import GOOD, FakePlants

SECRET = "password=hunter2 dsn=postgresql://ro:topsecret@10.0.0.9/ccc SELECT * FROM production_log"


def wrap(sa_class: type[Exception], driver_error: BaseException | None) -> Exception:
    return sa_class("SELECT 1", {"p": "x"}, driver_error)  # type: ignore[call-arg]


def op(driver: type[psycopg.Error] = psycopg.OperationalError) -> Exception:
    return wrap(OperationalError, driver(SECRET))


CASES: list[tuple[str, Exception, type[AppError], dict[str, str]]] = [
    # statement timeout: the plant answered, so it is a failed query, not an unreachable plant
    ("statement timeout", op(pg.QueryCanceled), PlantQueryError, {"plant": "p", "reason": "timeout"}),
    # write on the read-only session
    ("read-only violation", wrap(InternalError, pg.ReadOnlySqlTransaction(SECRET)), PlantQueryError, {"plant": "p"}),
    # genuine connection problems stay PLANT_UNREACHABLE
    ("connection refused", op(), PlantUnreachable, {"plant": "p"}),
    ("wrong password", op(pg.InvalidPassword), PlantUnreachable, {"plant": "p"}),
    ("server shutting down", op(pg.AdminShutdown), PlantUnreachable, {"plant": "p"}),
    ("deadlock (not a timeout)", op(pg.DeadlockDetected), PlantUnreachable, {"plant": "p"}),
    ("no driver error attached", wrap(OperationalError, None), PlantUnreachable, {"plant": "p"}),
    ("interface error", wrap(InterfaceError, psycopg.InterfaceError(SECRET)), PlantUnreachable, {"plant": "p"}),
    ("os error", OSError(SECRET), PlantUnreachable, {"plant": "p"}),
    ("asyncio timeout", TimeoutError(SECRET), PlantUnreachable, {"plant": "p"}),
    # other SQL failures stay PLANT_QUERY_FAILED without a reason
    ("undefined table", wrap(ProgrammingError, pg.UndefinedTable(SECRET)), PlantQueryError, {"plant": "p"}),
    ("data error", wrap(DataError, pg.DataError(SECRET)), PlantQueryError, {"plant": "p"}),
    ("other invalid state", wrap(InternalError, pg.IdleInTransactionSessionTimeout(SECRET)), PlantQueryError, {"plant": "p"}),
]  # fmt: skip


def _access(dbs: Any) -> PlantAccess:
    return PlantAccess(FakePlants(GOOD), dbs, _settings())  # type: ignore[arg-type]


@pytest.mark.parametrize(("label", "error", "expected", "details"), CASES, ids=[c[0] for c in CASES])
async def test_each_driver_error_maps_to_the_right_application_error(
    label: str, error: Exception, expected: type[AppError], details: dict[str, str]
) -> None:
    access = _access(FakePlantDatabases(FakePlantSession()))
    with pytest.raises(AppError) as caught:
        async with access.session("p"):
            raise error
    assert type(caught.value) is expected
    assert caught.value.details == details
    assert caught.value.http_status == 502
    assert caught.value.code == (
        "PLANT_UNREACHABLE" if expected is PlantUnreachable else "PLANT_QUERY_FAILED"
    )
    assert SECRET not in caught.value.message and "hunter2" not in str(caught.value.details)


async def test_timeout_and_read_only_log_lines_carry_the_sqlstate_but_never_the_message(
    caplog: pytest.LogCaptureFixture,
) -> None:
    access = _access(FakePlantDatabases(FakePlantSession()))
    with caplog.at_level(logging.DEBUG, logger="prodash.services.plant_access"):
        for error in (op(pg.QueryCanceled), wrap(InternalError, pg.ReadOnlySqlTransaction(SECRET))):
            with pytest.raises(PlantQueryError):
                async with access.session("p"):
                    raise error
    records = {r.levelno: r.getMessage() for r in caplog.records}
    assert records[logging.WARNING] == "plant statement timeout plant=p sqlstate=57014"
    assert records[logging.ERROR] == "plant read-only violation plant=p sqlstate=25006"  # alertable
    assert "hunter2" not in " ".join(r.getMessage() for r in caplog.records)


async def test_sqlstate_is_what_decides_not_the_class_alone() -> None:
    """An OperationalError without 57014 is never reported as a timeout, and 57014 always is."""
    access = _access(FakePlantDatabases(FakePlantSession()))
    for driver, expected in ((pg.LockNotAvailable, PlantUnreachable), (pg.QueryCanceled, PlantQueryError)):
        with pytest.raises(AppError) as caught:
            async with access.session("p"):
                raise op(driver)
        assert type(caught.value) is expected


# ---- cleanup and pool recovery with a real SQLAlchemy pool ---------------------------------------


class PooledDbs(PlantDatabases):
    """Real PlantDatabases (semaphore, session handling) over a one-connection SQLite pool."""

    def __init__(self, path: Path) -> None:
        super().__init__(_settings(plant_max_concurrency=1))
        self.engine = create_async_engine(
            f"sqlite+aiosqlite:///{path}", pool_size=1, max_overflow=0, pool_timeout=1
        )

    def _create_entry(self, url: Any) -> _PlantEntry:
        return _PlantEntry(
            engine=self.engine,
            sessions=async_sessionmaker(self.engine, expire_on_commit=False, autoflush=False),
            semaphore=asyncio.Semaphore(1),
        )


@pytest.mark.parametrize(
    "error", [op(pg.QueryCanceled), wrap(InternalError, pg.ReadOnlySqlTransaction(SECRET)), op()], ids=["timeout", "read-only", "refused"]
)  # fmt: skip
async def test_the_pool_recovers_after_each_error(error: Exception, tmp_path: Path) -> None:
    dbs = PooledDbs(tmp_path / "plant.db")
    access = _access(dbs)
    try:
        for _ in range(3):  # a leaked connection would starve the pool of 1 on the second round
            with pytest.raises(AppError):
                async with access.session("p") as session:
                    await session.execute(text("SELECT 1"))  # the connection is really in use here
                    assert dbs.engine.pool.checkedout() == 1  # type: ignore[attr-defined]
                    raise error
            assert dbs.engine.pool.checkedout() == 0  # type: ignore[attr-defined]
            assert not any(e.leases for e in dbs._entries.values())
        async with access.session("p") as session:  # and a normal request works afterwards
            assert (await session.execute(text("SELECT 1"))).scalar_one() == 1
    finally:
        await dbs.dispose()
        await dbs.engine.dispose()

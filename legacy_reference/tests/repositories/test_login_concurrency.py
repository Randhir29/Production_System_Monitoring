"""P2-01: failed logins are counted atomically and bcrypt stays off the event loop (agent.md §7.8).

Concurrency tests use a file-based SQLite database with a real connection pool, so every attempt
has its own connection and transaction. That proves the increment is a single atomic UPDATE; it
does not prove MySQL row-locking behaviour (see the dialect test and the P2-01 report).
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.dialects import mysql
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.models  # noqa: F401
from app.core.config import Settings
from app.core.errors import AuthError
from app.core.security import hash_password
from app.db.base import Base
from app.models import RefreshToken, User
from app.repositories.central.user_repo import RefreshTokenRepository, UserRepository
from app.services import auth as auth_module
from app.services.auth import AuthService
from tests.repositories.test_auth_service import PASSWORD, T0, Clock, _add_user

LOCK_UNTIL = T0 + timedelta(minutes=15)


@pytest.fixture
async def sessions(tmp_path: Path) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """A pooled file database: each session gets its own connection, unlike the StaticPool fixture."""
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'central.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


def _settings(**kw: object) -> Settings:
    values: dict[str, object] = {"login_max_attempts": 3, "login_lockout_minutes": 15}
    values.update(kw)
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        central_database_url="mysql+aiomysql://u:p@h/d",
        jwt_secret_key="s" * 40,
        **values,  # type: ignore[arg-type]
    )


def _service(session: AsyncSession, clock: Clock | None = None, **settings: object) -> AuthService:
    return AuthService(
        UserRepository(session), RefreshTokenRepository(session), _settings(**settings), clock or Clock()
    )


async def _attempt(sessions: async_sessionmaker[AsyncSession], password: str, **settings: object) -> str:
    """One login in its own session; returns 'ok', 'denied' or the name of an unexpected error."""
    async with sessions() as session:
        try:
            await _service(session, **settings).login("alice", password)
        except AuthError:
            return "denied"
        return "ok"


async def _state(sessions: async_sessionmaker[AsyncSession], uid: int) -> tuple[int, object]:
    async with sessions() as session:
        row = (await session.execute(select(User).where(User.id == uid))).scalar_one()
        return row.failed_login_count, row.locked_until


# ---- atomic counting -----------------------------------------------------------------------


async def test_single_wrong_password_counts_exactly_one(sessions) -> None:  # type: ignore[no-untyped-def]
    async with sessions() as s:
        uid = await _add_user(s)
    assert await _attempt(sessions, "wrong") == "denied"
    assert await _state(sessions, uid) == (1, None)


async def test_parallel_wrong_passwords_are_all_counted(sessions) -> None:  # type: ignore[no-untyped-def]
    """Before the fix 4 parallel failures left the counter at 1 (lost updates)."""
    async with sessions() as s:
        uid = await _add_user(s)
    results = await asyncio.gather(*[_attempt(sessions, "wrong", login_max_attempts=50) for _ in range(6)])
    assert results == ["denied"] * 6
    assert await _state(sessions, uid) == (6, None)


async def test_parallel_failures_reach_the_lockout_threshold(sessions) -> None:  # type: ignore[no-untyped-def]
    async with sessions() as s:
        uid = await _add_user(s)
    await asyncio.gather(*[_attempt(sessions, "wrong") for _ in range(5)])  # limit is 3
    count, locked_until = await _state(sessions, uid)
    assert count == 5
    assert locked_until == LOCK_UNTIL  # now + 15 minutes, from the fixed test clock


async def test_below_threshold_parallel_failures_do_not_lock(sessions) -> None:  # type: ignore[no-untyped-def]
    async with sessions() as s:
        uid = await _add_user(s)
    await asyncio.gather(*[_attempt(sessions, "wrong") for _ in range(2)])  # limit is 3
    assert await _state(sessions, uid) == (2, None)


async def test_locked_account_refuses_right_password_and_stops_counting(sessions) -> None:  # type: ignore[no-untyped-def]
    async with sessions() as s:
        uid = await _add_user(s)
    await asyncio.gather(*[_attempt(sessions, "wrong") for _ in range(3)])
    assert await _attempt(sessions, PASSWORD) == "denied"  # existing policy: locked means no login
    assert await _attempt(sessions, "wrong") == "denied"
    assert await _state(sessions, uid) == (3, LOCK_UNTIL)  # refused before verifying: no new failure


async def test_expired_lock_restarts_the_count_at_one(sessions) -> None:  # type: ignore[no-untyped-def]
    async with sessions() as s:
        uid = await _add_user(s, failed_login_count=3, locked_until=T0 - timedelta(minutes=1))
    assert await _attempt(sessions, "wrong") == "denied"
    assert await _state(sessions, uid) == (1, None)


async def test_success_clears_failures_and_lock(sessions) -> None:  # type: ignore[no-untyped-def]
    async with sessions() as s:
        uid = await _add_user(s)
    await asyncio.gather(*[_attempt(sessions, "wrong", login_max_attempts=50) for _ in range(2)])
    assert await _attempt(sessions, PASSWORD, login_max_attempts=50) == "ok"
    assert await _state(sessions, uid) == (0, None)


async def test_database_error_never_turns_into_a_successful_login(sessions, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    async with sessions() as s:
        await _add_user(s)

    async def boom(*args: object, **kwargs: object) -> int:
        raise RuntimeError("db down")

    monkeypatch.setattr(UserRepository, "record_failed_login", boom)
    async with sessions() as s:
        with pytest.raises(RuntimeError):  # surfaces as a 500, not as a login or a silent 401
            await _service(s).login("alice", "wrong")
    async with sessions() as s:
        assert (await s.execute(select(RefreshToken))).first() is None


# ---- the SQL itself ---------------------------------------------------------------------------


async def test_increment_is_one_sql_expression_and_count_is_assigned_first_on_mysql(central_session) -> None:  # type: ignore[no-untyped-def]
    """MySQL's SET sees columns it already assigned, so the count must come first (agent.md §7.8)."""
    captured: list[str] = []
    real_execute = central_session.execute

    async def spy(stmt, *a, **kw):  # type: ignore[no-untyped-def]
        captured.append(str(stmt.compile(dialect=mysql.dialect())))
        return await real_execute(stmt, *a, **kw)

    central_session.execute = spy  # type: ignore[method-assign]
    await UserRepository(central_session).record_failed_login(1, T0, 3, LOCK_UNTIL)
    update_sql = captured[0]
    assert "ELSE users.failed_login_count + %s END" in update_sql  # increment done by the database
    assert update_sql.index("failed_login_count=") < update_sql.index("locked_until=")
    assert update_sql.count("UPDATE") == 1 and "SELECT" not in update_sql


# ---- security behaviour kept --------------------------------------------------------------------


async def test_unknown_and_locked_users_still_pay_for_a_dummy_verify(sessions, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    calls: list[str] = []
    real = auth_module.verify_password
    monkeypatch.setattr(auth_module, "verify_password", lambda p, h: calls.append(h) or real(p, h))
    async with sessions() as s:
        await _add_user(s, failed_login_count=3, locked_until=LOCK_UNTIL)
        with pytest.raises(AuthError):
            await _service(s).login("nobody", "x")  # unknown user
        with pytest.raises(AuthError):
            await _service(s).login("alice", PASSWORD)  # locked user
    assert len(calls) == 2 and all(h == auth_module._dummy_hash() for h in calls)


# ---- bcrypt off the event loop --------------------------------------------------------------------


async def test_password_check_runs_in_a_worker_thread(sessions, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    threads: list[int] = []
    real = auth_module.verify_password

    def spy(password: str, password_hash: str) -> bool:
        threads.append(threading.get_ident())
        return real(password, password_hash)

    monkeypatch.setattr(auth_module, "verify_password", spy)
    async with sessions() as s:
        await _add_user(s)
    await _attempt(sessions, PASSWORD)
    assert threads and threading.get_ident() not in threads


async def test_event_loop_stays_responsive_during_a_login(sessions) -> None:  # type: ignore[no-untyped-def]
    """A cost-12 verify takes ~350 ms of CPU; the loop must keep ticking while it runs."""
    async with sessions() as s:
        await _add_user(s, password_hash=hash_password(PASSWORD))
    gaps: list[float] = []
    done = asyncio.Event()

    async def ticker() -> None:
        last = time.perf_counter()
        while not done.is_set():
            await asyncio.sleep(0.01)
            now = time.perf_counter()
            gaps.append(now - last)
            last = now

    task = asyncio.create_task(ticker())
    await asyncio.sleep(0.05)
    outcome = await _attempt(sessions, PASSWORD)
    done.set()
    await task
    assert outcome == "ok"
    assert max(gaps) < 0.15, f"event loop stalled for {max(gaps):.3f}s"

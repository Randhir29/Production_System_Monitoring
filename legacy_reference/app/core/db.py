"""Database engines (agent.md §7.4).

* Central DB: one pooled ``AsyncEngine`` built from ``CENTRAL_DATABASE_URL``.
* Plant DBs: read-only PostgreSQL, one pooled engine per (host, port, dbname, user), kept in a
  bounded LRU + TTL cache and guarded by a per-plant concurrency semaphore. Every connection
  acquisition is logged with its latency. Credentials are never logged.
"""

from __future__ import annotations

import asyncio
import hmac
import logging
import os
import sys
import time
from collections import OrderedDict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

from sqlalchemy import event, text
from sqlalchemy.engine import URL, Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings

logger = logging.getLogger("prodash.core.db")

SQL_PING = text("SELECT 1")

PlantKey = tuple[str, int, str, str]


def configure_event_loop_policy() -> None:
    """Use the selector event loop on Windows, which psycopg's async driver requires.

    Call before the loop is created (scripts, pytest). Under uvicorn the loop already exists
    when the app is imported, so start it with ``--loop app.core.db:selector_loop_factory``.
    """
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


def selector_loop_factory() -> asyncio.AbstractEventLoop:
    """Loop factory for ``uvicorn --loop``: a selector loop on every platform."""
    return asyncio.SelectorEventLoop()


def attach_query_timing(engine: Engine, name: str, slow_ms: int) -> None:
    """Log every statement's duration (DEBUG) and a WARNING when it exceeds ``slow_ms``.

    Only the first 80 characters of the statement text are logged, whitespace collapsed; bind
    parameters are never logged (agent.md §7.7).
    """

    @event.listens_for(engine, "before_cursor_execute")
    def _before(conn, cursor, statement, parameters, context, executemany):  # type: ignore[no-untyped-def]
        conn.info.setdefault("_query_started", []).append(time.perf_counter())

    @event.listens_for(engine, "after_cursor_execute")
    def _after(conn, cursor, statement, parameters, context, executemany):  # type: ignore[no-untyped-def]
        stack = conn.info.get("_query_started")
        if not stack:
            return
        elapsed_ms = (time.perf_counter() - stack.pop()) * 1000
        label = " ".join(str(statement).split())[:80]
        if elapsed_ms >= slow_ms:
            logger.warning("slow query engine=%s duration_ms=%.1f statement=%s", name, elapsed_ms, label)
        else:
            logger.debug("query engine=%s duration_ms=%.1f statement=%s", name, elapsed_ms, label)


def create_central_engine(settings: Settings) -> AsyncEngine:
    """Build the pooled async engine for the central DB (MySQL or PostgreSQL)."""
    engine = create_async_engine(
        settings.central_database_url.get_secret_value(),
        pool_size=settings.central_db_pool_size,
        max_overflow=settings.central_db_max_overflow,
        pool_timeout=settings.central_db_pool_timeout_s,
        pool_pre_ping=True,
        pool_recycle=1800,
        connect_args={"connect_timeout": settings.central_db_connect_timeout_s},
    )
    attach_query_timing(engine.sync_engine, "central", settings.slow_query_ms)
    return engine


def create_central_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Session factory for per-request central-DB sessions."""
    return async_sessionmaker(engine, expire_on_commit=False)


async def ping_engine(engine: AsyncEngine) -> bool:
    """Return True when ``SELECT 1`` succeeds on the engine; never raises."""
    try:
        async with engine.connect() as conn:
            await conn.execute(SQL_PING)
    except (SQLAlchemyError, OSError, TimeoutError) as exc:
        logger.warning("central database ping failed error=%s", type(exc).__name__)
        return False
    return True


@dataclass(slots=True, eq=False)
class _PlantEntry:
    """One cached plant engine. ``fingerprint`` identifies the password it was built with."""

    engine: AsyncEngine
    sessions: async_sessionmaker[AsyncSession]
    semaphore: asyncio.Semaphore
    created_at: float = field(default_factory=time.monotonic)
    fingerprint: str = field(default="", repr=False)
    leases: int = 0  # requests currently holding this entry (see PlantDatabases._acquire_entry)
    retired: bool = False  # removed from the cache; the engine is disposed once nobody holds it
    disposed: bool = False  # dispose() finished (or failed with an expected error): never run twice
    disposing: bool = False  # dispose() is running right now
    dispose_failed: bool = False  # dispose() raised an unexpected error; kept in PlantDatabases._failed
    host: str = ""  # identification for logs only (no credentials)
    dbname: str = ""


class PlantDatabases:
    """Per-plant read-only PostgreSQL access with engine caching.

    Usage::

        async with plant_dbs.session(host=h, port=p, dbname=d, user=u, password=pw) as session:
            await session.execute(...)
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._entries: OrderedDict[PlantKey, _PlantEntry] = OrderedDict()
        self._lock = asyncio.Lock() 
        self._bootstrapped: set[PlantKey] = set()
        self._retiring: set[_PlantEntry] = set()  # retired but still leased by running requests
        self._disposals: set[asyncio.Task[None]] = set()  # in-flight disposal tasks (strong references)
        self._failed: set[_PlantEntry] = set()  # engines whose dispose() raised an unexpected error
        self._salt = os.urandom(16)  # per process, memory only: fingerprints cannot be compared or reversed

    @staticmethod
    def build_url(host: str, port: int, dbname: str, user: str, password: str) -> URL:
        """Build the psycopg async URL; ``URL.create`` handles quoting of special characters."""
        return URL.create(
            "postgresql+psycopg",
            username=user,
            password=password,
            host=host,
            port=port,
            database=dbname,
        )

    def _create_entry(self, url: URL) -> _PlantEntry:
        s = self._settings
        engine = create_async_engine(
            url,
            pool_size=s.plant_db_pool_size,
            max_overflow=s.plant_db_max_overflow,
            pool_pre_ping=True,
            pool_recycle=1800,
            connect_args={
                "connect_timeout": s.plant_db_connect_timeout_s,
                "options": (
                    f"-c statement_timeout={int(s.plant_db_statement_timeout_ms)} "
                    "-c default_transaction_read_only=on"
                ),
            },
        )
        attach_query_timing(engine.sync_engine, "plant", s.slow_query_ms)
        return _PlantEntry(
            engine=engine,
            sessions=async_sessionmaker(engine, expire_on_commit=False, autoflush=False),
            semaphore=asyncio.Semaphore(s.plant_max_concurrency),
        )

    def _fingerprint(self, password: str) -> str:
        """Keyed one-way digest of the password, to notice a rotation without storing the secret."""
        return hmac.new(self._salt, password.encode(), "sha256").hexdigest()

    async def _acquire_entry(self, key: PlantKey, password: str, ttl_s: float) -> _PlantEntry:
        """Return the cached entry for ``key`` with a lease on it; callers must ``_release_entry``.

        The central ``plants`` row is read on every request, so a changed password arrives here
        as a different fingerprint. The stale entry is then replaced under the cache lock, which
        means no request can be handed the old engine once the new one exists. The lease is taken
        under the same lock so an engine can never be disposed between lookup and use.

        Cancellation safety: everything that changes state happens under the lock, with no
        ``await`` in between. Disposing superseded engines (slow, outside the lock) is shielded, so
        a cancelled caller cannot strand them, and if anything interrupts that wait the caller's
        lease is given back before the error propagates. A lease is therefore either handed to
        the caller or released, never lost.
        """
        fingerprint = self._fingerprint(password)
        async with self._lock:
            removed: list[_PlantEntry] = []
            now = time.monotonic()
            for k, e in list(self._entries.items()):
                if now - e.created_at > ttl_s:
                    removed.append(self._entries.pop(k))
            entry = self._entries.get(key)
            if entry is not None and entry.fingerprint != fingerprint:
                removed.append(self._entries.pop(key))
                logger.info("plant db credentials changed, engine replaced host=%s db=%s", key[0], key[2])
                entry = None
            if entry is None:
                host, port, dbname, user = key
                entry = self._create_entry(self.build_url(host, port, dbname, user, password))
                entry.fingerprint = fingerprint
                entry.host, entry.dbname = host, dbname
                self._entries[key] = entry
            self._entries.move_to_end(key)
            while len(self._entries) > self._settings.plant_engine_cache_max:
                _, evicted = self._entries.popitem(last=False)
                if evicted is not entry:
                    removed.append(evicted)
            entry.leases += 1
            idle = [e for e in removed if self._take_out(e)]
        if idle:
            try:
                await self._dispose_in_background(idle)
            except BaseException:
                await self._release_entry(entry)
                raise
        return entry

    def _take_out(self, entry: _PlantEntry) -> bool:
        """Mark an entry retired (no await). True if idle, i.e. its engine can be disposed now."""
        entry.retired = True
        if entry.leases == 0:
            return True
        self._retiring.add(entry)  # disposed when its last request lets go, or at shutdown
        return False

    async def _release_entry(self, entry: _PlantEntry) -> None:
        """Give a lease back; dispose a retired entry's engine when the last lease goes."""
        entry.leases -= 1
        if entry.retired and entry.leases == 0:
            await self._dispose_in_background([entry])

    async def _retire(self, entry: _PlantEntry) -> None:
        """Take an entry out of service; dispose its engine now, or when the last request lets go."""
        if self._take_out(entry):
            await self._dispose_in_background([entry])

    def _start_disposal(self, entries: list[_PlantEntry]) -> asyncio.Task[None]:
        """Run the disposal of ``entries`` as a tracked task, so shutdown can wait for it."""
        task = asyncio.get_running_loop().create_task(self._dispose_engines(entries))
        self._disposals.add(task)
        task.add_done_callback(self._disposals.discard)
        return task

    async def _dispose_in_background(self, entries: list[_PlantEntry]) -> None:
        """Dispose ``entries`` and wait for it, but let it finish even if the caller is cancelled."""
        await asyncio.shield(self._start_disposal(entries))

    async def _wait_for_disposals(self) -> None:
        """Wait until no disposal task is running (also those started while waiting)."""
        while self._disposals:
            await asyncio.wait(set(self._disposals))  # unlike gather, never cancels the tasks

    async def _dispose_engines(self, entries: list[_PlantEntry]) -> None:
        for entry in entries:  # one engine's failure never stops the next one (L-2)
            await self._dispose_engine(entry)

    async def _dispose_engine(self, entry: _PlantEntry) -> None:
        """Dispose one engine at most once at a time.

        * Success: ``disposed``.
        * ``SQLAlchemyError`` / ``OSError``: logged as a warning and treated as disposed (best effort;
          the pool has already dropped what it could).
        * Any other exception: logged as an error with its type only, the entry is *not* marked
          disposed, and it stays in ``_failed`` so shutdown retries it once and reports leftovers.
        """
        if entry.disposed or entry.disposing:
            return
        entry.disposing = True
        self._retiring.discard(entry)
        try:
            await entry.engine.dispose()
        except (SQLAlchemyError, OSError) as exc:
            entry.disposed = True
            self._failed.discard(entry)
            logger.warning(
                "plant engine dispose failed error=%s host=%s db=%s",
                type(exc).__name__,
                entry.host,
                entry.dbname,
            )
        except Exception as exc:  # noqa: BLE001 - isolate this engine so the rest of the batch is disposed
            entry.dispose_failed = True
            self._failed.add(entry)
            logger.error(
                "plant engine dispose failed unexpectedly error=%s host=%s db=%s",
                type(exc).__name__,
                entry.host,
                entry.dbname,
            )
        else:
            entry.disposed = True
            entry.dispose_failed = False
            self._failed.discard(entry)
        finally:
            entry.disposing = False

    @property
    def undisposed_engines(self) -> int:
        """Engines whose disposal failed unexpectedly and has not succeeded since."""
        return len(self._failed)

    @asynccontextmanager
    async def session(
        self,
        *,
        host: str,
        port: int,
        dbname: str,
        user: str,
        password: str,
    ) -> AsyncIterator[AsyncSession]:
        """Yield a read-only session on the given plant database.

        The connection is established (or checked out of the pool) before yielding, and the
        attempt is logged with its latency in milliseconds. Connection errors propagate
        unchanged after being logged.
        """
        key: PlantKey = (host, port, dbname, user)
        entry = await self._acquire_entry(key, password, self._settings.plant_engine_ttl_s)
        try:
            async with entry.semaphore:
                session = entry.sessions()
                started = time.perf_counter()
                try:
                    await session.connection()
                except Exception as exc:
                    logger.warning(
                        "plant db connection failed host=%s port=%s db=%s latency_ms=%.1f error=%s",
                        host,
                        port,
                        dbname,
                        (time.perf_counter() - started) * 1000,
                        type(exc).__name__,
                    )
                    await session.close()
                    raise
                logger.info(
                    "plant db connection ok host=%s port=%s db=%s latency_ms=%.1f",
                    host,
                    port,
                    dbname,
                    (time.perf_counter() - started) * 1000,
                )
                try:
                    yield session
                finally:
                    await session.close()
        finally:
            await self._release_entry(entry)

    @asynccontextmanager
    async def rw_session(
        self,
        *,
        host: str,
        port: int,
        dbname: str,
        user: str,
        password: str,
    ) -> AsyncIterator[AsyncSession]:
        """Yield a short-lived read-write session (unpooled), used only for the PL/pgSQL bootstrap.

        Plant data stays read-only: regular sessions come from ``session()`` (§7.4, §8.4.6).
        """
        s = self._settings
        engine = create_async_engine(
            self.build_url(host, port, dbname, user, password),
            poolclass=NullPool,
            connect_args={
                "connect_timeout": s.plant_db_connect_timeout_s,
                "options": f"-c statement_timeout={int(s.plant_db_statement_timeout_ms)}",
            },
        )
        started = time.perf_counter()
        try:
            async with AsyncSession(engine, expire_on_commit=False) as session:
                await session.connection()
                logger.info(
                    "plant db rw connection ok host=%s port=%s db=%s latency_ms=%.1f",
                    host, port, dbname, (time.perf_counter() - started) * 1000,
                )  # fmt: skip
                yield session
        finally:
            await engine.dispose()

    def is_bootstrapped(self, host: str, port: int, dbname: str, user: str) -> bool:
        """Whether the gap functions were already verified/created for this plant (D-21)."""
        return (host, port, dbname, user) in self._bootstrapped

    def mark_bootstrapped(self, host: str, port: int, dbname: str, user: str) -> None:
        self._bootstrapped.add((host, port, dbname, user))

    async def invalidate(self, host: str, port: int, dbname: str, user: str) -> None:
        """Drop the cached engine for a plant (e.g. after its credentials change).

        The engine is disposed now if idle, otherwise when its last running request finishes.
        """
        self._bootstrapped.discard((host, port, dbname, user))
        async with self._lock:
            entry = self._entries.pop((host, port, dbname, user), None)
            idle = entry is not None and self._take_out(entry)
        if entry is not None and idle:
            await self._dispose_in_background([entry])

    async def dispose(self) -> None:
        """Dispose every plant engine (application shutdown) and wait until it is done.

        Covers cached engines, retired engines that running requests still hold (a late lease
        release then does nothing) and disposals already in flight, e.g. after a credential
        rotation. Engines whose disposal failed unexpearlier get one more attempt; any that still
        fail are reported in the log and counted in ``undisposed_engines``. Safe to call twice.
        """
        previously_failed = list(self._failed)
        async with self._lock:
            entries = [*self._entries.values(), *self._retiring]
            self._entries.clear()
            for entry in entries:
                entry.retired = True
        if entries:
            self._start_disposal(entries)
        await self._wait_for_disposals()
        if previously_failed:
            self._start_disposal(previously_failed)
            await self._wait_for_disposals()
        if self._failed:
            logger.error("shutdown: %d plant engine(s) could not be disposed", len(self._failed))

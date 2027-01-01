"""Resolve a plant's credentials and open read-only sessions (agent.md §7.4).

Maps driver errors to ``PlantUnreachable`` / ``PlantQueryError``; messages never carry the DSN.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from sqlalchemy.exc import (
    DataError,
    DBAPIError,
    InterfaceError,
    InternalError,
    OperationalError,
    ProgrammingError,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.db import PlantDatabases
from app.core.errors import AppError, PlantNotFound, PlantQueryError, PlantUnreachable
from app.repositories.central.plant_repo import PlantRecord, PlantRepository
from app.repositories.plant.connectivity_repo import ConnectivityRepository

logger = logging.getLogger("prodash.services.plant_access")

# PostgreSQL SQLSTATE codes (stable across drivers and server versions).
SQLSTATE_QUERY_CANCELED = "57014"  # statement_timeout (the only source of cancellation in this app)
SQLSTATE_READ_ONLY_TRANSACTION = "25006"  # a write on a default_transaction_read_only session


def _sqlstate(exc: BaseException) -> str | None:
    """The 5-character SQLSTATE of a driver error wrapped by SQLAlchemy, if there is one."""
    state = getattr(getattr(exc, "orig", None), "sqlstate", None)
    return state if isinstance(state, str) else None


class PlantFunctionsUnavailable(AppError):
    """The V2 gap PL/pgSQL functions are missing and could not be created."""

    http_status = 502
    code = "PLANT_FUNCTIONS_UNAVAILABLE"
    message = "Plant database helper functions are unavailable"

    def __init__(self, plant: str) -> None:
        super().__init__(plant=plant)


def _has_credentials(record: PlantRecord) -> bool:
    return bool(record.host_ip and record.db_database and record.db_user)


class PlantAccess:
    """Opens plant sessions by ``short_name`` using credentials from the central ``plants`` table."""

    def __init__(
        self,
        plants: PlantRepository,
        databases: PlantDatabases,
        settings: Settings,
        release_central: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self._plants = plants
        self._databases = databases
        self._settings = settings
        self._release_central = release_central

    async def resolve(self, plant: str) -> PlantRecord:
        """Return the plant row, or raise ``PlantNotFound`` (also when credentials are incomplete)."""
        record = await self._plants.get_by_short_name(plant)
        if record is None or not _has_credentials(record):
            raise PlantNotFound(plant)
        return record

    async def _resolve_and_release(self, plant: str) -> PlantRecord:
        """Look the plant up, then hand the central DB connection back before any plant I/O.

        The central session is open for the whole request, and a finished read still keeps its
        pooled connection until the transaction ends. A plant query can run for minutes, so the
        connection is released here (P2-02); the session itself stays usable and takes a new
        connection if the request reads the central DB again. ``record`` is a plain dataclass,
        so nothing depends on the released transaction.
        """
        record = await self.resolve(plant)
        if self._release_central is not None:
            await self._release_central()
        return record

    def _target(self, record: PlantRecord) -> dict[str, object]:
        return {
            "host": record.host_ip,
            "port": self._settings.plant_db_port,
            "dbname": record.db_database,
            "user": record.db_user,
            "password": record.db_password or "",
        }

    @asynccontextmanager
    async def session(self, plant: str) -> AsyncIterator[AsyncSession]:
        """Yield a read-only session on the plant DB.

        Raises ``PlantNotFound``, ``PlantUnreachable`` (connect/OS errors) or ``PlantQueryError``
        (the database answered but the statement failed). Two cases are told apart by SQLSTATE,
        because the driver puts them in classes that would otherwise be misreported:

        * ``57014`` (statement timeout) arrives as ``OperationalError``, the same class as a refused
          connection. The plant was reachable, so it is a ``PlantQueryError`` with ``reason="timeout"``.
        * ``25006`` (write on the read-only session) arrives as ``InternalError``. It is a failed
          statement, logged at ERROR because it means the code tried to write to a plant database.

        Clients only ever see the fixed envelope, never the driver message or SQL.
        """
        record = await self._resolve_and_release(plant)
        try:
            async with self._databases.session(**self._target(record)) as session:  # type: ignore[arg-type]
                yield session
        except (OperationalError, InterfaceError, OSError, TimeoutError) as exc:
            state = _sqlstate(exc)
            if state == SQLSTATE_QUERY_CANCELED:
                logger.warning("plant statement timeout plant=%s sqlstate=%s", plant, state)
                raise PlantQueryError(plant, reason="timeout") from exc
            logger.warning(
                "plant unreachable plant=%s error=%s sqlstate=%s", plant, type(exc).__name__, state
            )
            raise PlantUnreachable(plant) from exc
        except (ProgrammingError, DataError, InternalError) as exc:
            state = _sqlstate(exc)
            if state == SQLSTATE_READ_ONLY_TRANSACTION:
                logger.error("plant read-only violation plant=%s sqlstate=%s", plant, state)
            else:
                logger.warning(
                    "plant query failed plant=%s error=%s sqlstate=%s", plant, type(exc).__name__, state
                )
            raise PlantQueryError(plant) from exc

    async def ensure_gap_functions(self, plant: str) -> None:
        """Make sure the V2 gap helper functions exist; runs once per plant per process (D-21).

        A read-only check comes first. If they are missing they are created over a separate
        read-write connection; a permission failure is logged and tolerated only when the
        functions turn out to exist, otherwise ``PlantFunctionsUnavailable`` is raised.
        """
        record = await self._resolve_and_release(plant)
        target = self._target(record)
        key = (record.host_ip, self._settings.plant_db_port, record.db_database, record.db_user)
        if self._databases.is_bootstrapped(*key):  # type: ignore[arg-type]
            return

        async with self.session(plant) as ro:
            if await ConnectivityRepository(ro).gap_functions_exist():
                self._databases.mark_bootstrapped(*key)  # type: ignore[arg-type]
                return

        try:
            async with self._databases.rw_session(**target) as rw:  # type: ignore[arg-type]
                await ConnectivityRepository(rw).create_gap_functions()
        except DBAPIError as exc:
            logger.warning("gap function bootstrap failed plant=%s error=%s", plant, type(exc).__name__)
            async with self.session(plant) as ro:
                if not await ConnectivityRepository(ro).gap_functions_exist():
                    raise PlantFunctionsUnavailable(plant) from exc
        self._databases.mark_bootstrapped(*key)  # type: ignore[arg-type]

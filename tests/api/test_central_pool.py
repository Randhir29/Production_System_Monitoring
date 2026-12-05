"""P2-02: a request must not hold a central-DB connection while it waits on a plant database.

The central DB is a file SQLite database behind a real, tiny connection pool, so
``engine.pool.checkedout()`` shows exactly how many connections are in use. Plant databases
are fakes. No server or network is involved.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

import app.models  # noqa: F401
from app.api import deps
from app.core.config import Settings
from app.db.base import Base
from app.domain.static_config import parse_static_config
from app.main import create_app
from app.models import Plant
from app.repositories.central.carousel_repo import CarouselRepository
from app.repositories.central.plant_repo import PlantRepository
from app.services.carousel_config import CarouselConfigService
from app.services.plant_access import PlantAccess
from tests.unit.fakes import FakePlantDatabases, FakeResult

STATIC = parse_static_config(
    "plants: {kochi: Kochi}\nplant_name: X\ncarousal_speed: {1: 50, 2: 48}\n"
    "interruption_to_exclude_minutes: 5\nplants_with_device_id: []\n"
)
T0, T1 = datetime(2026, 1, 5, 14, 0, 0), datetime(2026, 1, 5, 15, 0, 0)
LEGACY_URL = "/prodash/getUnderPerformingScales/kochi/10/0/1767599400/1767603000"
V1_URL = "/api/v1/plants/kochi/scales/under-performing?from_ts=1767599400&to_ts=1767603000"


def _settings() -> Settings:
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        central_database_url="mysql+aiomysql://u:p@h/d",
        jwt_secret_key="k" * 40,
        auth_enabled=False,
    )


async def _central(tmp_path: Path, pool_size: int, timeout: float) -> AsyncEngine:
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{tmp_path / 'central.db'}",
        pool_size=pool_size,
        max_overflow=0,
        pool_timeout=timeout,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as seed:
        seed.add(Plant(id=1, short_name="kochi", plant_name="Kochi", zone="S", host_ip="10.0.0.1",
                       db_user="ro", db_password="pw", db_database="ccc"))  # fmt: skip
        await seed.commit()
    return engine


class PlantSide:
    """Fake plant session: records central pool usage when the plant query runs, optionally waits."""

    def __init__(self, engine: AsyncEngine, before_query: Callable[[], Any] | None = None) -> None:
        self.engine = engine
        self.before_query = before_query
        self.checked_out_during_query: list[int] = []

    async def execute(self, stmt: Any, params: Any = None) -> FakeResult:
        self.checked_out_during_query.append(self.engine.pool.checkedout())  # type: ignore[attr-defined]
        if self.before_query is not None:
            await self.before_query()
        if "first_cyl_time" in str(stmt):
            return FakeResult([SimpleNamespace(system_id=1, first_cyl_time=T0, last_cyl_time=T1)])  # type: ignore[list-item]
        return FakeResult([SimpleNamespace(machine_id=1, system_id=1, device_id=1, cnt=30)])  # type: ignore[list-item]


class UnreachableDbs:
    @asynccontextmanager
    async def session(self, **target: Any) -> AsyncIterator[Any]:
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))
        yield  # pragma: no cover


def _app(engine: AsyncEngine, dbs: Any) -> Any:
    settings = _settings()
    app = create_app(settings)
    app.state.settings = settings
    app.state.central_sessionmaker = async_sessionmaker(engine, expire_on_commit=False)  # real lifecycle
    app.dependency_overrides[deps.get_static_config] = lambda: STATIC
    app.dependency_overrides[deps.get_plant_databases] = lambda: dbs
    return app


def _client(app: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t", timeout=30
    )


async def test_central_connection_is_free_while_the_plant_query_runs(tmp_path: Path) -> None:
    engine = await _central(tmp_path, pool_size=1, timeout=1)
    plant = PlantSide(engine)
    async with _client(_app(engine, FakePlantDatabases(plant))) as c:  # type: ignore[arg-type]
        response = await c.get(LEGACY_URL)
    assert response.status_code == 200
    assert plant.checked_out_during_query and set(plant.checked_out_during_query) == {0}
    assert engine.pool.checkedout() == 0  # type: ignore[attr-defined]
    await engine.dispose()


async def test_more_concurrent_plant_queries_than_central_connections_all_run(tmp_path: Path) -> None:
    """6 requests are inside their plant query at the same moment, with only 2 central connections.

    Each plant query waits until all 6 have arrived. If a request kept its central connection,
    only 2 could ever get that far and the rest would hit the 1 s pool timeout.
    """
    n = 6
    engine = await _central(tmp_path, pool_size=2, timeout=1)
    arrived = 0
    everyone_here = asyncio.Event()

    async def wait_for_everyone() -> None:
        nonlocal arrived
        if not everyone_here.is_set():
            arrived += 1
            if arrived == n:
                everyone_here.set()
        await asyncio.wait_for(everyone_here.wait(), timeout=10)

    plant = PlantSide(engine, wait_for_everyone)
    async with _client(_app(engine, FakePlantDatabases(plant))) as c:  # type: ignore[arg-type]
        responses = await asyncio.gather(*[c.get(LEGACY_URL) for _ in range(n)])
    assert [r.status_code for r in responses] == [200] * n
    assert engine.pool.checkedout() == 0  # type: ignore[attr-defined]
    await engine.dispose()


async def test_pool_timeout_is_a_503_envelope_with_the_request_id(tmp_path: Path) -> None:
    engine = await _central(tmp_path, pool_size=1, timeout=0.2)
    plant = PlantSide(engine)
    async with _client(_app(engine, FakePlantDatabases(plant))) as c:  # type: ignore[arg-type]
        hog = await engine.connect()  # occupies the only central connection
        try:
            response = await c.get(V1_URL, headers={"X-Request-ID": "rid-503"})
        finally:
            await hog.close()
        recovered = await c.get(LEGACY_URL)  # the app is fine once the connection is free again
    body = response.json()
    assert response.status_code == 503
    assert body["status"] == "failure" and body["error"]["code"] == "SERVICE_BUSY"
    assert body["request_id"] == "rid-503" and response.headers["retry-after"] == "1"
    assert "sqlite" not in response.text.lower() and "pool" not in response.text.lower()  # no internals
    assert recovered.status_code == 200
    assert engine.pool.checkedout() == 0  # type: ignore[attr-defined]
    await engine.dispose()


async def test_connections_are_returned_when_the_plant_is_unreachable(tmp_path: Path) -> None:
    engine = await _central(tmp_path, pool_size=1, timeout=1)
    async with _client(_app(engine, UnreachableDbs())) as c:
        responses = [await c.get(V1_URL) for _ in range(3)]  # would starve a pool of 1 if leaked
    assert [r.status_code for r in responses] == [502] * 3
    assert {r.json()["error"]["code"] for r in responses} == {"PLANT_UNREACHABLE"}
    assert engine.pool.checkedout() == 0  # type: ignore[attr-defined]
    await engine.dispose()


async def test_unknown_plant_is_still_404_and_returns_its_connection(tmp_path: Path) -> None:
    engine = await _central(tmp_path, pool_size=1, timeout=1)
    async with _client(_app(engine, FakePlantDatabases(PlantSide(engine)))) as c:  # type: ignore[arg-type]
        responses = [await c.get("/api/v1/plants/nowhere/scales/under-performing") for _ in range(3)]
    assert [r.status_code for r in responses] == [404] * 3
    assert engine.pool.checkedout() == 0  # type: ignore[attr-defined]
    await engine.dispose()


async def test_earlier_central_reads_are_released_too_as_in_reports(tmp_path: Path) -> None:
    """Reports read the carousel config from the central DB before querying the plant."""
    engine = await _central(tmp_path, pool_size=1, timeout=1)
    plant = PlantSide(engine)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as session:
        carousels = CarouselConfigService(PlantRepository(session), CarouselRepository(session))
        await carousels.get_config("kochi")
        assert engine.pool.checkedout() == 1  # type: ignore[attr-defined]  # the read left the connection busy
        access = PlantAccess(
            PlantRepository(session),
            FakePlantDatabases(plant),  # type: ignore[arg-type]
            _settings(),
            release_central=session.rollback,
        )
        async with access.session("kochi") as plant_session:
            await plant_session.execute("first_cyl_time")
        assert plant.checked_out_during_query == [0]
        assert (await carousels.get_config("kochi")) == {}  # the session keeps working afterwards
    assert engine.pool.checkedout() == 0  # type: ignore[attr-defined]
    await engine.dispose()


async def test_access_without_a_release_callback_behaves_as_before(tmp_path: Path) -> None:
    engine = await _central(tmp_path, pool_size=1, timeout=1)
    plant = PlantSide(engine)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as session:
        access = PlantAccess(PlantRepository(session), FakePlantDatabases(plant), _settings())  # type: ignore[arg-type]
        async with access.session("kochi") as plant_session:
            await plant_session.execute("first_cyl_time")
        assert plant.checked_out_during_query == [1]  # no callback: the connection is still held
    await engine.dispose()

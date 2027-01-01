"""H-1 over HTTP: envelope, request ID, no leaks, legacy payloads and pool recovery for plant SQL errors.

Plant databases are fakes that raise driver exceptions; the central DB is a real pooled SQLite file.
Nothing here talks to PostgreSQL.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg import errors as pg
from sqlalchemy.exc import InternalError, OperationalError

from tests.api.test_central_pool import LEGACY_URL, V1_URL, PlantSide, _app, _central, _client
from tests.unit.fakes import FakePlantDatabases

SECRET = "password=hunter2 dsn=postgresql://ro:topsecret@10.0.0.9/ccc SELECT 1 params={'x': 42}"
LEAKS = ("hunter2", "topsecret", "10.0.0.9", "SELECT", "params", "psycopg", "QueryCanceled")


class RaisingSide(PlantSide):
    def __init__(self, engine: Any, error: Exception | None) -> None:
        super().__init__(engine)
        self.error = error

    async def execute(self, stmt: Any, params: Any = None) -> Any:
        if self.error is not None:
            raise self.error
        return await super().execute(stmt, params)


def _timeout() -> Exception:
    return OperationalError("SELECT 1", {"x": 42}, pg.QueryCanceled(SECRET))


def _read_only() -> Exception:
    return InternalError("INSERT INTO t", {"x": 42}, pg.ReadOnlySqlTransaction(SECRET))


def _refused() -> Exception:
    return OperationalError("SELECT 1", {"x": 42}, psycopg.OperationalError(SECRET))


@pytest.fixture
def logs() -> Iterator[list[str]]:
    lines: list[str] = []

    class Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            lines.append(record.getMessage())

    handler = Capture()
    root = logging.getLogger("prodash")
    old = root.level
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    yield lines
    root.removeHandler(handler)
    root.setLevel(old)


@pytest.mark.parametrize(
    ("make_error", "code", "details"),
    [
        (_timeout, "PLANT_QUERY_FAILED", {"plant": "kochi", "reason": "timeout"}),
        (_read_only, "PLANT_QUERY_FAILED", {"plant": "kochi"}),
        (_refused, "PLANT_UNREACHABLE", {"plant": "kochi"}),
    ],
    ids=["timeout", "read-only", "unreachable"],
)
async def test_envelope_request_id_and_no_leaks(
    make_error: Any, code: str, details: dict[str, str], tmp_path: Path, logs: list[str]
) -> None:
    engine = await _central(tmp_path, pool_size=1, timeout=1)
    side = RaisingSide(engine, make_error())
    async with _client(_app(engine, FakePlantDatabases(side))) as c:  # type: ignore[arg-type]
        response = await c.get(V1_URL, headers={"X-Request-ID": "rid-h1"})
    body = response.json()
    assert response.status_code == 502 and response.headers["x-request-id"] == "rid-h1"
    assert body["status"] == "failure" and body["request_id"] == "rid-h1"
    assert body["error"]["code"] == code and body["error"]["details"] == details
    assert set(body) == {"status", "error", "request_id"}
    everything = response.text + " ".join(logs)
    for leak in LEAKS:
        assert leak not in everything, leak
    await engine.dispose()


async def test_central_pool_recovers_and_the_next_request_succeeds(tmp_path: Path) -> None:
    engine = await _central(tmp_path, pool_size=1, timeout=1)
    side = RaisingSide(engine, _timeout())
    async with _client(_app(engine, FakePlantDatabases(side))) as c:  # type: ignore[arg-type]
        failed = [await c.get(V1_URL) for _ in range(3)]  # a leak would starve the pool of 1
        side.error = None
        recovered = await c.get(LEGACY_URL)
    assert [r.status_code for r in failed] == [502, 502, 502]
    assert recovered.status_code == 200
    assert engine.pool.checkedout() == 0  # type: ignore[attr-defined]
    await engine.dispose()


async def test_legacy_routes_keep_their_payload_for_the_new_mappings(tmp_path: Path) -> None:
    """E19 answers HTTP 200 with the legacy exception_type payload for any plant error (D-19 family)."""
    engine = await _central(tmp_path, pool_size=1, timeout=1)
    payloads = []
    for make_error in (_timeout, _read_only, _refused):
        side = RaisingSide(engine, make_error())
        async with _client(_app(engine, FakePlantDatabases(side))) as c:  # type: ignore[arg-type]
            response = await c.get(LEGACY_URL)
        payloads.append((response.status_code, response.json()))
    assert [p[0] for p in payloads] == [200, 200, 200]
    assert payloads[0][1] == payloads[1][1] == payloads[2][1]  # identical shape as before the change
    assert "exception_type" in payloads[0][1]
    await engine.dispose()

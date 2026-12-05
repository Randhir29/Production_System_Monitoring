"""P2-06: every request, including an unhandled 500, leaves exactly one access-log line (agent.md §7.7)."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator
from typing import Any

import httpx
import pytest

from app.core.errors import PlantUnreachable
from tests.api.test_request_id import GENERATED, _app, _raw_get, _rid

LINE = re.compile(
    r"request method=(?P<method>\w+) path=(?P<path>\S+) status=(?P<status>\d+) "
    r"duration_ms=(?P<ms>[\d.]+) request_id=(?P<rid>\S+)$"
)
SECRET_MESSAGE = "password=hunter2 dsn=postgresql://ro:topsecret@10.0.0.1/ccc"


class AccessOnly(logging.Handler):
    """Keeps only 'prodash.access' records, so other application log lines are not counted."""

    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        if record.name == "prodash.access":
            self.lines.append(record.getMessage())


@pytest.fixture
def lines() -> Iterator[list[str]]:
    """Every record of the 'prodash.access' logger, as seen from its parent logger."""
    handler = AccessOnly()
    parent = logging.getLogger("prodash")
    access = logging.getLogger("prodash.access")
    old_level, old_parent_level = access.level, parent.level
    access.setLevel(logging.INFO)
    parent.addHandler(handler)
    parent.setLevel(logging.INFO)
    yield handler.lines
    parent.removeHandler(handler)
    access.setLevel(old_level)
    parent.setLevel(old_parent_level)


def _app_with_routes() -> Any:
    app = _app()

    @app.get("/ok")
    async def ok() -> dict[str, str]:
        return {"hello": "world"}

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError(SECRET_MESSAGE)

    @app.get("/plant-down")
    async def plant_down() -> None:
        raise PlantUnreachable("kochi")

    @app.get("/needs-int")
    async def needs_int(n: int) -> int:
        return n

    return app


def _only(lines: list[str]) -> dict[str, str]:
    assert len(lines) == 1, lines
    match = LINE.match(lines[0])
    assert match, lines[0]
    return match.groupdict()


async def test_unhandled_error_is_logged_once_with_status_500_and_the_validated_id(lines: list[str]) -> None:
    app = _app_with_routes()
    headers, body = await _raw_get(app, _rid(b"rid-500"), "/boom", server_error=True)
    entry = _only(lines)
    assert entry["status"] == "500" and entry["method"] == "GET" and entry["path"] == "/boom"
    assert entry["rid"] == headers["x-request-id"] == json.loads(body)["request_id"] == "rid-500"
    assert float(entry["ms"]) >= 0


async def test_unhandled_error_with_an_unsafe_id_logs_the_generated_one(lines: list[str]) -> None:
    app = _app_with_routes()
    headers, body = await _raw_get(app, _rid(b"evil id status=200"), "/boom", server_error=True)
    entry = _only(lines)
    assert GENERATED.fullmatch(entry["rid"])
    assert entry["rid"] == headers["x-request-id"] == json.loads(body)["request_id"]
    assert "evil" not in lines[0]


async def test_unhandled_error_leaks_nothing_to_the_log_line_or_the_client(lines: list[str]) -> None:
    app = _app_with_routes()
    _, body = await _raw_get(
        app,
        [*_rid(b"rid-1"), (b"authorization", b"Bearer TOKEN-VALUE-123")],
        "/boom",
        server_error=True,
    )
    for secret in ("hunter2", "topsecret", "kaboom", "RuntimeError", "TOKEN-VALUE-123", "Bearer"):
        assert secret not in lines[0] and secret not in body.decode()
    assert json.loads(body)["error"]["code"] == "INTERNAL_ERROR"
    assert set(json.loads(body)) == {"status", "error", "request_id"}


async def test_unhandled_error_over_a_client_is_a_500_response_and_one_line(lines: list[str]) -> None:
    app = _app_with_routes()
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
        response = await c.get("/boom?token=SECRET-QUERY", headers={"X-Request-ID": "rid-http"})
    assert response.status_code == 500 and response.headers["x-request-id"] == "rid-http"
    entry = _only(lines)
    assert entry["status"] == "500" and entry["rid"] == "rid-http"
    assert "SECRET-QUERY" not in lines[0]  # query strings are never logged


async def test_success_and_handled_errors_are_logged_exactly_once_each(lines: list[str]) -> None:
    app = _app_with_routes()
    expected = [
        ("/ok", 200),
        ("/plant-down", 502),  # AppError -> handled by the envelope handler
        ("/needs-int?n=x", 422),  # validation error
        ("/missing-route", 404),  # HTTP exception
    ]
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        for i, (path, status) in enumerate(expected):
            lines.clear()
            response = await c.get(path, headers={"X-Request-ID": f"rid-{i}"})
            entry = _only(lines)
            assert response.status_code == status and entry["status"] == str(status)
            assert entry["rid"] == response.headers["x-request-id"] == f"rid-{i}"
            assert entry["path"] == path.split("?")[0]


async def test_the_server_error_path_does_not_double_log_across_requests(lines: list[str]) -> None:
    app = _app_with_routes()
    for i in range(3):
        await _raw_get(app, _rid(f"rid-{i}".encode()), "/boom", server_error=True)
        await _raw_get(app, _rid(f"ok-{i}".encode()), "/ok")
    statuses = [LINE.match(m).group("status") for m in lines]  # type: ignore[union-attr]
    assert statuses == ["500", "200"] * 3


async def test_a_failing_log_handler_does_not_break_the_response(
    lines: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    class FullDisk:
        def write(self, text: str) -> None:
            raise OSError("disk full")

        def flush(self) -> None:
            pass

    monkeypatch.setattr(logging, "raiseExceptions", False)  # logging then swallows handler errors
    broken = logging.StreamHandler(FullDisk())  # a standard handler: it reports write errors itself
    logging.getLogger("prodash").addHandler(broken)
    try:
        app = _app_with_routes()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            response = await c.get("/ok")
        assert response.status_code == 200 and response.json() == {"hello": "world"}
    finally:
        logging.getLogger("prodash").removeHandler(broken)

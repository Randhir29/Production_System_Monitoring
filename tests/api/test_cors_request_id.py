"""R-02: CORS preflight requests get a validated request ID and exactly one access-log line."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import Any

import httpx
import pytest

from app.core.config import Settings
from app.main import create_app
from tests.api.test_request_id import GENERATED, _raw_get

ORIGIN = "https://app.example"
HEALTH = "/api/v1/health/live"


class AccessOnly(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        if record.name == "prodash.access":
            self.lines.append(record.getMessage())


@pytest.fixture
def lines() -> Iterator[list[str]]:
    handler = AccessOnly()
    parent, access = logging.getLogger("prodash"), logging.getLogger("prodash.access")
    old_levels = parent.level, access.level
    parent.addHandler(handler)
    parent.setLevel(logging.INFO)
    access.setLevel(logging.INFO)
    yield handler.lines
    parent.removeHandler(handler)
    parent.setLevel(old_levels[0])
    access.setLevel(old_levels[1])


def _app(**kw: Any) -> Any:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        central_database_url="mysql+aiomysql://u:p@h/d",
        jwt_secret_key="k" * 40,
        auth_enabled=False,
        cors_origins=[ORIGIN],
        **kw,
    )
    app = create_app(settings)
    app.state.settings = settings
    return app


def _preflight_headers(request_id: str | None = None, origin: str = ORIGIN) -> dict[str, str]:
    headers = {
        "Origin": origin,
        "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "authorization",
    }
    if request_id is not None:
        headers["X-Request-ID"] = request_id
    return headers


async def test_preflight_gets_the_request_id_and_one_log_line(lines: list[str]) -> None:
    app = _app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        response = await c.options(HEALTH, headers=_preflight_headers("rid-pre"))
    assert response.status_code == 200
    assert response.headers["x-request-id"] == "rid-pre"
    assert response.headers["access-control-allow-origin"] == ORIGIN  # CORS still answers
    assert "GET" in response.headers["access-control-allow-methods"]
    assert len(lines) == 1
    assert "method=OPTIONS" in lines[0] and "status=200" in lines[0] and "request_id=rid-pre" in lines[0]


async def test_preflight_without_an_id_gets_a_generated_one(lines: list[str]) -> None:
    app = _app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        response = await c.options(HEALTH, headers=_preflight_headers())
    rid = response.headers["x-request-id"]
    assert GENERATED.fullmatch(rid)
    assert len(lines) == 1 and f"request_id={rid}" in lines[0]


@pytest.mark.parametrize(
    "value", [b"bad id", b"x" * 65, b"x status=200 forged=1", b"a;b", b"abc\r\nX-Evil: 1", b""]
)
async def test_unsafe_ids_on_a_preflight_are_replaced(value: bytes, lines: list[str]) -> None:
    app = _app()
    headers = [
        (b"origin", ORIGIN.encode()),
        (b"access-control-request-method", b"GET"),
        (b"x-request-id", value),
    ]
    scope_headers, _ = await _raw_get_options(app, headers)
    rid = scope_headers["x-request-id"]
    assert GENERATED.fullmatch(rid) and scope_headers["access-control-allow-origin"] == ORIGIN
    assert len(lines) == 1 and f"request_id={rid}" in lines[0]
    assert value.decode("latin-1") not in lines[0] or value == b""
    assert "x-evil" not in scope_headers


async def _raw_get_options(app: Any, headers: list[tuple[bytes, bytes]]) -> tuple[dict[str, str], bytes]:
    """Like ``_raw_get`` but an OPTIONS request (header bytes no HTTP client would send)."""
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "OPTIONS",
        "scheme": "http",
        "path": HEALTH,
        "raw_path": HEALTH.encode(),
        "query_string": b"",
        "headers": headers,
        "server": ("t", 80),
        "client": ("127.0.0.1", 1),
        "state": {},
    }
    await app(scope, receive, send)
    start = next(m for m in sent if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return {k.decode().lower(): v.decode("latin-1") for k, v in start["headers"]}, body


async def test_a_disallowed_origin_preflight_is_still_identified_and_logged_once(lines: list[str]) -> None:
    app = _app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        response = await c.options(HEALTH, headers=_preflight_headers("rid-bad", "https://evil.example"))
    assert response.status_code == 400  # CORS policy unchanged: the origin is refused
    assert "access-control-allow-origin" not in response.headers
    assert response.headers["x-request-id"] == "rid-bad"
    assert len(lines) == 1 and "status=400" in lines[0] and "request_id=rid-bad" in lines[0]


async def test_normal_requests_keep_their_cors_headers_ids_and_single_log_line(lines: list[str]) -> None:
    app = _app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        ok = await c.get(HEALTH, headers={"Origin": ORIGIN, "X-Request-ID": "rid-get"})
        missing = await c.get("/api/v1/nope", headers={"Origin": ORIGIN, "X-Request-ID": "rid-404"})
    assert ok.status_code == 200 and ok.headers["access-control-allow-origin"] == ORIGIN
    assert ok.headers["x-request-id"] == "rid-get"
    assert missing.status_code == 404 and missing.json()["request_id"] == "rid-404"
    assert missing.headers["access-control-allow-origin"] == ORIGIN
    assert [m.split()[-1] for m in lines] == ["request_id=rid-get", "request_id=rid-404"]


async def test_without_cors_nothing_changes(lines: list[str]) -> None:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        central_database_url="mysql+aiomysql://u:p@h/d",
        jwt_secret_key="k" * 40,
        auth_enabled=False,
    )
    app = create_app(settings)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        response = await c.get(HEALTH, headers={"Origin": ORIGIN, "X-Request-ID": "rid-x"})
    assert "access-control-allow-origin" not in response.headers
    assert response.headers["x-request-id"] == "rid-x" and len(lines) == 1


async def test_unhandled_error_with_cors_enabled_is_logged_once(lines: list[str]) -> None:
    app = _app()

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("kaboom")

    headers, _ = await _raw_get(app, [(b"x-request-id", b"rid-5")], "/boom", server_error=True)
    assert headers["x-request-id"] == "rid-5"
    assert len(lines) == 1 and "status=500" in lines[0] and "request_id=rid-5" in lines[0]

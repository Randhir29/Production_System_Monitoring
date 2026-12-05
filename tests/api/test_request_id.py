"""P2-05: client-supplied X-Request-ID is echoed and logged only if it is safe (agent.md §7.7)."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator
from typing import Any

import httpx
import pytest

from app.core.config import Settings
from app.main import create_app, resolve_request_id

GENERATED = re.compile(r"[0-9a-f]{32}")
HEALTH = "/api/v1/health/live"


def _app(**kw: Any) -> Any:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        central_database_url="mysql+aiomysql://u:p@h/d",
        jwt_secret_key="k" * 40,
        auth_enabled=kw.pop("auth_enabled", False),
        **kw,
    )
    app = create_app(settings)
    app.state.settings = settings  # the lifespan is not run by these tests
    return app


class LogCapture(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(record.getMessage())


@pytest.fixture
def access_log() -> Iterator[LogCapture]:
    handler = LogCapture()
    logger = logging.getLogger("prodash.access")
    old_level = logger.level
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    yield handler
    logger.removeHandler(handler)
    logger.setLevel(old_level)


async def _raw_get(
    app: Any, headers: list[tuple[bytes, bytes]], path: str = HEALTH, *, server_error: bool = False
) -> tuple[dict[str, str], bytes]:
    """Call the ASGI app directly, so header bytes that no HTTP client would send can be tested."""
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": headers,
        "server": ("t", 80),
        "client": ("127.0.0.1", 1),
        "state": {},
    }
    if server_error:  # an unhandled exception is re-raised to the server after the 500 is sent
        with pytest.raises(RuntimeError):
            await app(scope, receive, send)
    else:
        await app(scope, receive, send)
    start = next(m for m in sent if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return {k.decode().lower(): v.decode("latin-1") for k, v in start["headers"]}, body


def _rid(value: bytes) -> list[tuple[bytes, bytes]]:
    return [(b"x-request-id", value)]


# ---- the rule itself -----------------------------------------------------------------------


@pytest.mark.parametrize("value", ["rid-42", "a", "A.b_c-9", "x" * 64, "0123456789abcdef" * 4])
def test_valid_ids_are_kept(value: str) -> None:
    assert resolve_request_id(value) == value


UNSAFE = [
    "",
    "x" * 65,
    "x" * 5000,
    " ",
    "a b",
    " abc",
    "abc ",
    "abc\n",
    "abc\r\nX-Evil: 1",
    "a\tb",
    "a\x00b",
    "a\x1bb",
    "a\x7fb",
    "x status=200 forged=1",
    "a;b",
    "a/b",
    "a,b",
    "<script>",
    "a=b",
    "réq",
    "ｒｉｄ",
    chr(0x202E) + "evil",  # right-to-left override
]


@pytest.mark.parametrize("value", UNSAFE)
def test_unsafe_ids_are_replaced_by_a_generated_one(value: str) -> None:
    result = resolve_request_id(value)
    assert GENERATED.fullmatch(result) and result != value


def test_missing_id_is_generated_and_each_one_is_different() -> None:
    first, second = resolve_request_id(None), resolve_request_id(None)
    assert GENERATED.fullmatch(first) and first != second


# ---- over HTTP: header, envelope and access log agree --------------------------------------------


async def test_valid_id_is_echoed_in_header_envelope_and_log(access_log: LogCapture) -> None:
    app = _app()

    @app.get("/needs-int")
    async def needs_int(n: int) -> int:
        return n

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        ok = await c.get(HEALTH, headers={"X-Request-ID": "rid-42"})
        bad = await c.get("/needs-int?n=x", headers={"X-Request-ID": "rid-43"})
        missing = await c.get("/api/v1/nope", headers={"X-Request-ID": "rid-44"})
    assert ok.headers["x-request-id"] == "rid-42"
    assert bad.status_code == 422 and bad.headers["x-request-id"] == "rid-43"
    assert bad.json()["request_id"] == "rid-43"
    assert missing.status_code == 404 and missing.json()["request_id"] == "rid-44"
    assert len(access_log.lines) == 3
    assert "request_id=rid-42" in access_log.lines[0] and "status=200" in access_log.lines[0]
    assert "request_id=rid-43" in access_log.lines[1] and "status=422" in access_log.lines[1]
    assert "request_id=rid-44" in access_log.lines[2] and "status=404" in access_log.lines[2]


async def test_missing_header_gets_a_generated_id_used_everywhere(access_log: LogCapture) -> None:
    app = _app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        ok = await c.get(HEALTH)
        err = await c.get("/api/v1/nope")
    assert GENERATED.fullmatch(ok.headers["x-request-id"])
    assert err.json()["request_id"] == err.headers["x-request-id"] != ok.headers["x-request-id"]
    assert f"request_id={ok.headers['x-request-id']}" in access_log.lines[0]


RAW_UNSAFE = [
    b"abc\r\nX-Evil: 1",
    b"abc\nforged log line",
    b"a\tb",
    b"a\x00b",
    b"a\x1bb",
    b"a b",
    b" abc",
    b"",
    b"x" * 65,
    b"x" * 5000,
    b"x status=200 forged=1",
    "réq".encode("latin-1"),
    "ｒ".encode(),
    b"a;b",
]


@pytest.mark.parametrize("value", RAW_UNSAFE)
async def test_unsafe_header_bytes_are_never_reflected(value: bytes, access_log: LogCapture) -> None:
    app = _app()
    headers, body = await _raw_get(app, _rid(value))
    echoed = headers["x-request-id"]
    assert GENERATED.fullmatch(echoed)
    assert len(access_log.lines) == 1
    line = access_log.lines[0]
    assert f"request_id={echoed}" in line and "\n" not in line and "\r" not in line
    supplied = value.decode("latin-1")
    assert supplied == "" or (supplied not in line and supplied not in " ".join(headers.values()))
    assert b"forged" not in body and "x-evil" not in headers


async def test_unsafe_id_is_replaced_in_the_error_envelope_too(access_log: LogCapture) -> None:
    app = _app()
    headers, body = await _raw_get(app, _rid(b"evil value status=200"), "/api/v1/nope")
    envelope = json.loads(body)
    assert envelope["request_id"] == headers["x-request-id"]
    assert GENERATED.fullmatch(envelope["request_id"])
    assert f"request_id={envelope['request_id']}" in access_log.lines[0]
    assert "evil" not in access_log.lines[0] and "evil" not in body.decode()


async def test_unhandled_error_response_uses_the_validated_id() -> None:
    app = _app()

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("kaboom")

    good_headers, good_body = await _raw_get(app, _rid(b"rid-500"), "/boom", server_error=True)
    assert good_headers["x-request-id"] == "rid-500" and json.loads(good_body)["request_id"] == "rid-500"
    bad_headers, bad_body = await _raw_get(app, _rid(b"bad id"), "/boom", server_error=True)
    assert GENERATED.fullmatch(bad_headers["x-request-id"])
    assert json.loads(bad_body)["request_id"] == bad_headers["x-request-id"]


async def test_only_the_first_of_several_id_headers_counts() -> None:
    app = _app()
    first_ok, _ = await _raw_get(app, [(b"x-request-id", b"rid-first"), (b"x-request-id", b"evil id")])
    assert first_ok["x-request-id"] == "rid-first"
    first_bad, _ = await _raw_get(app, [(b"x-request-id", b"evil id"), (b"x-request-id", b"rid-second")])
    assert GENERATED.fullmatch(first_bad["x-request-id"])


async def test_authentication_and_response_shapes_are_unchanged() -> None:
    app = _app(auth_enabled=True)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        live = await c.get(HEALTH, headers={"X-Request-ID": "bad id"})
        denied = await c.get("/api/v1/meta/plant-name", headers={"X-Request-ID": "rid-401"})
    assert live.status_code == 200 and live.json()["status"] == "ok"
    assert denied.status_code == 401 and denied.headers["www-authenticate"] == "Bearer"
    assert set(denied.json()) == {"status", "error", "request_id"}
    assert denied.json()["request_id"] == "rid-401"

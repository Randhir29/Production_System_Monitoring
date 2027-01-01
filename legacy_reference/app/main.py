"""FastAPI application factory (agent.md §7.2, §7.6, §7.9).

Run with::

    uvicorn app.main:app --loop app.core.db:selector_loop_factory
"""

from __future__ import annotations

import json
import logging
import logging.config
import re
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request, Response, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api import legacy as legacy_api
from app.api import v1 as v1_api
from app.core.cache import TTLCache
from app.core.config import Settings, get_settings
from app.core.db import (
    PlantDatabases,
    configure_event_loop_policy,
    create_central_engine,
    create_central_sessionmaker,
)
from app.core.errors import AppError, ServiceBusy
from app.domain.static_config import load_static_config

logger = logging.getLogger("prodash.main")
access_logger = logging.getLogger("prodash.access")

REQUEST_ID_HEADER = "X-Request-ID"
# Letters, digits, dot, underscore and hyphen, 1-64 characters (agent.md §7.7). Matched with
# fullmatch: a "$" anchor would also accept a trailing newline.
REQUEST_ID_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,64}")


def resolve_request_id(supplied: str | None) -> str:
    """Return the client's request id if it is safe to echo and log, else a fresh server-side id.

    The id is copied into a response header, the error envelope and log lines, so anything that
    could forge a log entry or a header (line breaks, spaces, control characters, ``key=value``
    text, non-ASCII, very long values) is replaced rather than sanitised.
    """
    if supplied is not None and REQUEST_ID_PATTERN.fullmatch(supplied):
        return supplied
    return uuid.uuid4().hex


class _JsonFormatter(logging.Formatter):
    """One JSON object per log line."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def _configure_logging(settings: Settings) -> None:
    logging.config.dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {
                "json": {"()": _JsonFormatter},
                "plain": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"},
            },
            "handlers": {
                "console": {
                    "class": "logging.StreamHandler",
                    "formatter": "json" if settings.log_json else "plain",
                }
            },
            "loggers": {"prodash": {"level": settings.log_level, "handlers": ["console"]}},
        }
    )


def _log_access(request: Request, status_code: int, started: float, request_id: str) -> None:
    """One access-log line per request: method, path (no query string), status, duration, id."""
    access_logger.info(
        "request method=%s path=%s status=%s duration_ms=%.1f request_id=%s",
        request.method,
        request.url.path,
        status_code,
        (time.perf_counter() - started) * 1000,
        request_id,
    )


def _error_response(
    request: Request,
    http_status: int,
    code: str,
    message: str,
    details: Any = None,
) -> JSONResponse:
    """Build the v1 error envelope (§7.6). Never carries stack traces, SQL or DSNs."""
    request_id = getattr(request.state, "request_id", None) or uuid.uuid4().hex
    body = {
        "status": "failure",
        "error": {"code": code, "message": message, "details": details or {}},
        "request_id": request_id,
    }
    return JSONResponse(body, status_code=http_status, headers={REQUEST_ID_HEADER: request_id})


async def _http_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    code = {401: "UNAUTHENTICATED", 403: "FORBIDDEN", 404: "NOT_FOUND"}.get(
        exc.status_code, f"HTTP_{exc.status_code}"
    )
    message = exc.detail if isinstance(exc.detail, str) else "Request failed"
    response = _error_response(request, exc.status_code, code, message)
    for name, value in (exc.headers or {}).items():
        response.headers[name] = value
    return response


async def _validation_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    errors = jsonable_encoder(exc.errors(), exclude={"input", "ctx", "url"})
    return _error_response(
        request,
        422,
        "VALIDATION_ERROR",
        "Request validation failed",
        {"errors": errors},
    )


async def _app_error_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)
    response = _error_response(request, exc.http_status, exc.code, exc.message, exc.details)
    if exc.http_status == 401:
        response.headers["WWW-Authenticate"] = "Bearer"
    return response


async def _pool_timeout_handler(request: Request, exc: Exception) -> JSONResponse:
    """A pool had no free connection within its timeout: answer 503 instead of a generic 500."""
    logger.warning("database pool timeout path=%s", request.url.path)
    response = await _app_error_handler(request, ServiceBusy())
    response.headers["Retry-After"] = "1"
    return response


async def _unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error(
        "unhandled exception method=%s path=%s",
        request.method,
        request.url.path,
        exc_info=exc,
    )
    return _error_response(
        request,
        status.HTTP_500_INTERNAL_SERVER_ERROR,
        "INTERNAL_ERROR",
        "An unexpected error occurred",
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application: routers, middleware, exception handlers and lifespan."""
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_event_loop_policy()
        _configure_logging(cfg)
        load_static_config(cfg.static_plant_config_path)  # fail fast on a missing/invalid file
        engine = create_central_engine(cfg)
        app.state.settings = cfg
        app.state.central_engine = engine
        app.state.central_sessionmaker = create_central_sessionmaker(engine)
        app.state.plant_databases = PlantDatabases(cfg)
        app.state.response_cache = TTLCache(cfg.response_cache_ttl_s, cfg.response_cache_max_entries)
        logger.info("startup complete env=%s", cfg.app_env)
        try:
            yield
        finally:
            await app.state.plant_databases.dispose()
            await engine.dispose()
            logger.info("shutdown complete")

    docs = cfg.docs_active
    app = FastAPI(
        title=cfg.app_name,
        version="0.1.0",
        debug=cfg.debug,
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
    )

    # Registered before the request-id middleware on purpose: the middleware added last is the
    # outermost, and it must see CORS preflight (OPTIONS) requests that CORSMiddleware answers itself.
    if cfg.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cfg.cors_origins,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.middleware("http")
    async def request_id_middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = resolve_request_id(request.headers.get(REQUEST_ID_HEADER))
        request.state.request_id = request_id
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            # Unhandled: ServerErrorMiddleware (outside this one) answers with the 500 handler and
            # re-raises to the server, so the request would otherwise leave no access-log line.
            _log_access(request, status.HTTP_500_INTERNAL_SERVER_ERROR, started, request_id)
            raise
        response.headers[REQUEST_ID_HEADER] = request_id
        _log_access(request, response.status_code, started, request_id)
        return response

    app.add_exception_handler(StarletteHTTPException, _http_exception_handler)
    app.add_exception_handler(RequestValidationError, _validation_exception_handler)
    app.add_exception_handler(AppError, _app_error_handler)
    app.add_exception_handler(PoolTimeoutError, _pool_timeout_handler)
    app.add_exception_handler(Exception, _unhandled_exception_handler)

    app.include_router(v1_api.router, prefix=cfg.api_v1_prefix)
    if cfg.legacy_api_enabled:
        app.include_router(legacy_api.router, prefix=cfg.legacy_prefix)

    return app


app = create_app()

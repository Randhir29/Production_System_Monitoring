"""Application factory: routers, middleware, exception handlers and lifespan (agent.md 2.4)."""

import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

import sentry_sdk
from fastapi import FastAPI, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__
from app.core.config import Settings, get_settings
from app.core.db import create_engine, create_sessionmaker, use_selector_loop_on_windows
from app.core.errors import AppError, service_busy
from app.core.logging import configure_logging, request_id_var, resolve_request_id, sap_id_var, user_id_var
from app.core.metrics import DB_POOL_IN_USE, HTTP_REQUESTS, HTTP_SECONDS
from app.core.migrations import is_current
from app.core.redis import make_redis
from app.core.security import hash_password, make_hasher
from app.modules.audit.api import router as audit_router
from app.modules.auth.api import admin_router, auth_router
from app.modules.settings.api import router as settings_router
from app.modules.system.api import metrics_router
from app.modules.system.api import router as system_router

logger = logging.getLogger("prodash.main")
API_PREFIX = "/api/v1"
REQUEST_ID_HEADER = "X-Request-ID"


def _envelope(
    request: Request, status_code: int, code: str, message: str, details: dict[str, Any] | None = None
) -> JSONResponse:
    request_id = request_id_var.get() or uuid.uuid4().hex
    body = {
        "status": "failure",
        "error": {"code": code, "message": message, "details": details or {}},
        "request_id": request_id,
    }
    return JSONResponse(body, status_code=status_code, headers={REQUEST_ID_HEADER: request_id})


async def _app_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)
    response = _envelope(request, exc.http_status, exc.code, exc.message, exc.details)
    if exc.http_status == 401:
        response.headers["WWW-Authenticate"] = "Bearer"
    return response


async def _http_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    mapping = {401: "UNAUTHENTICATED", 403: "FORBIDDEN", 404: "NOT_FOUND", 405: "NOT_FOUND"}
    code = mapping.get(exc.status_code, "CONFLICT" if exc.status_code == 409 else "INTERNAL_ERROR")
    return _envelope(
        request, exc.status_code, code, "Not found" if exc.status_code in (404, 405) else "Request failed"
    )


async def _validation_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    errors = jsonable_encoder(exc.errors(), exclude={"input", "ctx", "url"})
    return _envelope(request, 422, "VALIDATION_ERROR", "Request validation failed", {"errors": errors})


async def _pool_timeout(request: Request, exc: Exception) -> JSONResponse:
    logger.warning("database pool timeout", extra={"path": request.url.path})
    return await _app_error(request, service_busy())


async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
    logger.error("unhandled exception", exc_info=exc, extra={"path": request.url.path})
    return _envelope(request, 500, "INTERNAL_ERROR", "An unexpected error occurred")


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        use_selector_loop_on_windows()
        configure_logging(cfg.tech.log_level)
        if cfg.sentry_dsn:
            sentry_sdk.init(dsn=cfg.sentry_dsn, before_send=_strip_request_data)
        engine = create_engine(
            cfg.central_database_url.get_secret_value(), cfg.tech.pool_size, cfg.tech.max_overflow,
            cfg.tech.connect_timeout_seconds, cfg.tech.pool_timeout_seconds,
        )  # fmt: skip
        try:
            if not await is_current(engine):
                raise RuntimeError("The database is not at the expected migration. Run: alembic upgrade head")
            hasher = make_hasher(cfg.tech.argon2)
            app.state.settings = cfg
            app.state.engine = engine
            app.state.sessionmaker = create_sessionmaker(engine)
            app.state.hasher = hasher
            app.state.dummy_hash = await asyncio.to_thread(hash_password, hasher, uuid.uuid4().hex)
            redis = make_redis(cfg.redis_url.get_secret_value())
            try:
                await redis.ping()
            except Exception:  # Redis down at start is allowed; requests fall back to the database
                logger.warning("redis unreachable at start; running degraded")
            app.state.redis = redis
        except BaseException:
            await engine.dispose()
            raise
        logger.info("startup complete", extra={"path": API_PREFIX})
        try:
            yield
        finally:
            if app.state.redis is not None:
                await app.state.redis.aclose()
            await engine.dispose()
            logger.info("shutdown complete")

    docs = cfg.app_env != "production"
    app = FastAPI(
        title="ProDash API", version=__version__, lifespan=lifespan,
        docs_url="/docs" if docs else None, redoc_url=None, openapi_url="/openapi.json" if docs else None,
    )  # fmt: skip
    if cfg.tech.cors_origins:
        app.add_middleware(
            CORSMiddleware, allow_origins=cfg.tech.cors_origins, allow_credentials=True,
            allow_methods=["*"], allow_headers=["*"],
        )  # fmt: skip

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = resolve_request_id(request.headers.get(REQUEST_ID_HEADER))
        request_id_var.set(request_id)
        user_id_var.set(None)
        sap_id_var.set(None)
        started = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            response.headers[REQUEST_ID_HEADER] = request_id
            return response
        finally:
            elapsed = time.perf_counter() - started
            route = getattr(request.scope.get("route"), "path", "unmatched")
            HTTP_REQUESTS.labels(request.method, route, str(status)).inc()
            HTTP_SECONDS.labels(request.method, route).observe(elapsed)
            engine = getattr(request.app.state, "engine", None)
            if engine is not None:
                DB_POOL_IN_USE.labels(process="api").set(engine.pool.checkedout())
            logger.info(
                "request",
                extra={"path": request.url.path, "status": status, "duration_ms": round(elapsed * 1000, 1)},
            )

    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(PoolTimeoutError, _pool_timeout)
    app.add_exception_handler(Exception, _unhandled)

    for router in (system_router, auth_router, admin_router, settings_router, audit_router):
        app.include_router(router, prefix=API_PREFIX)
    app.include_router(metrics_router)
    return app


def _strip_request_data(event: Any, hint: Any) -> Any:
    """Remove bodies, cookies and authorisation headers before sending to Sentry (agent.md 16.3)."""
    request = event.get("request")
    if request:
        for key in ("data", "cookies", "headers", "query_string"):
            request.pop(key, None)
    return event

"""OpenAPI declares the 503 SERVICE_BUSY response on the v1 routes that use the central DB (§7.6)."""

from __future__ import annotations

from pathlib import Path

from app.core.config import Settings
from app.main import create_app
from app.schemas.errors import ErrorEnvelope
from tests.api.test_central_pool import V1_URL, PlantSide, _app, _central, _client
from tests.unit.fakes import FakePlantDatabases

ENVELOPE_REF = "#/components/schemas/ErrorEnvelope"


def _spec() -> dict:  # type: ignore[type-arg]
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        central_database_url="mysql+aiomysql://u:p@h/d",
        jwt_secret_key="k" * 40,
    )
    return create_app(settings).openapi()


def _responses(spec: dict, path: str, method: str) -> dict:  # type: ignore[type-arg]
    return dict(spec["paths"][path][method]["responses"])


def test_central_db_routes_declare_503_with_the_error_envelope() -> None:
    spec = _spec()
    declared = [
        ("/api/v1/auth/login", "post"),
        ("/api/v1/auth/refresh", "post"),
        ("/api/v1/auth/me", "get"),
        ("/api/v1/plants/registry", "get"),
        ("/api/v1/plants/{plant}/connectivity", "get"),
        ("/api/v1/plants/{plant}/scales/under-performing", "get"),
        ("/api/v1/plants/{plant}/scales/inaccurate", "get"),
        ("/api/v1/plants/{plant}/tables/scale-efficiency", "get"),
        ("/api/v1/plants/{plant}/reports/performance", "get"),
    ]
    for path, method in declared:
        r = _responses(spec, path, method)
        assert r["503"]["content"]["application/json"]["schema"]["$ref"] == ENVELOPE_REF, (path, method)
    assert "ErrorEnvelope" in spec["components"]["schemas"]


def test_other_routes_and_contracts_are_unchanged() -> None:
    spec = _spec()
    assert "503" not in _responses(spec, "/api/v1/meta/plant-name", "get")  # static data only
    assert "503" not in _responses(spec, "/api/v1/health/live", "get")
    ready = _responses(spec, "/api/v1/health/ready", "get")["503"]  # keeps its own readiness model
    assert ready["content"]["application/json"]["schema"]["$ref"] != ENVELOPE_REF
    ok = _responses(spec, "/api/v1/plants/{plant}/scales/under-performing", "get")["200"]
    assert "UnderPerformingResponse" in ok["content"]["application/json"]["schema"]["$ref"]


async def test_a_real_503_response_matches_the_declared_schema(tmp_path: Path) -> None:
    engine = await _central(tmp_path, pool_size=1, timeout=0.2)
    async with _client(_app(engine, FakePlantDatabases(PlantSide(engine)))) as c:  # type: ignore[arg-type]
        hog = await engine.connect()
        try:
            response = await c.get(V1_URL)
        finally:
            await hog.close()
    assert response.status_code == 503
    envelope = ErrorEnvelope.model_validate(response.json())
    assert envelope.error.code == "SERVICE_BUSY" and response.headers["retry-after"] == "1"
    await engine.dispose()

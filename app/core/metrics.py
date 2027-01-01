"""Prometheus metrics (agent.md 16.1). Multi-process mode is used when PROMETHEUS_MULTIPROC_DIR is set."""

import os

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest
from prometheus_client.multiprocess import MultiProcessCollector

HTTP_REQUESTS = Counter("prodash_http_requests_total", "HTTP requests", ["method", "route", "status"])
HTTP_SECONDS = Histogram("prodash_http_request_seconds", "HTTP request duration", ["method", "route"])
CACHE_REQUESTS = Counter("prodash_cache_requests_total", "Cache lookups", ["result"])
LOGINS = Counter("prodash_logins_total", "Login attempts", ["mode", "result"])
DB_POOL_IN_USE = Gauge(
    "prodash_db_pool_in_use", "Connections checked out", ["process"], multiprocess_mode="livesum"
)


def render_metrics() -> bytes:
    if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
        registry = CollectorRegistry()
        MultiProcessCollector(registry)  # type: ignore[no-untyped-call]
        return generate_latest(registry)
    return generate_latest()

"""Redis helpers: counters and JSON cache (agent.md 2.3). Callers decide the fallback when Redis is down."""

import json
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import RedisError

__all__ = [
    "Redis",
    "RedisError",
    "cache_delete",
    "cache_get",
    "cache_set",
    "counter_get",
    "counter_incr",
    "make_redis",
]


def make_redis(url: str) -> Redis:
    return Redis.from_url(url, decode_responses=True, socket_connect_timeout=2, socket_timeout=2)


async def counter_incr(r: Redis, key: str, ttl_seconds: int) -> int:
    """Add 1 and restart the expiry, so the lock lasts ttl_seconds after the last failure."""
    async with r.pipeline(transaction=True) as pipe:
        pipe.incr(key)
        pipe.expire(key, ttl_seconds)
        value, _ = await pipe.execute()
    return int(value)


async def counter_get(r: Redis, key: str) -> int:
    raw = await r.get(key)
    return int(raw) if raw else 0


async def cache_get(r: Redis, key: str) -> Any | None:
    raw = await r.get(key)
    return json.loads(raw) if raw else None


async def cache_set(r: Redis, key: str, value: Any, ttl_seconds: int) -> None:
    await r.set(key, json.dumps(value), ex=ttl_seconds)


async def cache_delete(r: Redis, *keys: str) -> None:
    if keys:
        await r.delete(*keys)

"""Sync worker, P0 stub: heartbeat only. It reads no plant database (plant code arrives in P1)."""

import asyncio
import logging
import os
import signal
import time
from pathlib import Path

from prometheus_client import Gauge, start_http_server

from app.core.logging import configure_logging

LOG = logging.getLogger("prodash_sync")
HEARTBEAT = Gauge("prodash_job_last_success_timestamp", "Unix time of the last successful run", ["job"])
HEARTBEAT_FILE = Path(os.environ.get("SYNC_HEARTBEAT_FILE", "/tmp/prodash_sync_heartbeat"))  # noqa: S108
METRICS_PORT = int(os.environ.get("SYNC_METRICS_PORT", "9101"))
TICK_SECONDS = 15


async def run(stop: asyncio.Event) -> None:
    start_http_server(METRICS_PORT)
    LOG.info("sync worker started")
    while not stop.is_set():
        now = time.time()
        HEARTBEAT.labels("heartbeat").set(now)
        HEARTBEAT_FILE.write_text(str(now))
        try:
            await asyncio.wait_for(stop.wait(), timeout=TICK_SECONDS)
        except TimeoutError:
            continue
    LOG.info("sync worker stopped")


def main() -> None:
    configure_logging(os.environ.get("LOG_LEVEL", "INFO"))
    stop = asyncio.Event()

    async def runner() -> None:
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            try:
                loop.add_signal_handler(sig, stop.set)
            except NotImplementedError:  # Windows: Ctrl+C raises KeyboardInterrupt instead
                signal.signal(sig, lambda *_: stop.set())
        await run(stop)

    asyncio.run(runner())


if __name__ == "__main__":
    main()

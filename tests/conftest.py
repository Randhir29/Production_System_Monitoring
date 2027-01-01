import asyncio
import sys

from app.core.db import use_selector_loop_on_windows

use_selector_loop_on_windows()


def pytest_configure() -> None:
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

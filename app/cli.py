"""Command line: create-super-admin, seed-test-users (agent.md 13.8).

The password comes from a hidden prompt, or from stdin when it is piped. Never from an argument.
"""

import argparse
import asyncio
import getpass
import sys
from typing import Any

from app.core.config import Settings, get_settings
from app.core.db import create_engine, create_sessionmaker, use_selector_loop_on_windows
from app.core.errors import AppError
from app.core.migrations import is_current
from app.core.security import make_hasher
from app.modules.auth import service as auth_service
from app.modules.masters.service import create_test_master
from app.modules.settings.service import get_int

TEST_ZONE, TEST_REGION, TEST_PLANT, TEST_PLANT_NAME = "TZ", "Test Region", "TEST1", "Test Plant"
# role -> scope kind given to the test user of that role
TEST_ROLES: dict[str, str] = {
    "super_admin": "none",
    "admin": "none",
    "hqo": "none",
    "zonal_operation": "zone",
    "plant_incharge": "plant",
    "maintenance_officer": "plant",
    "planning_officer": "plant",
    "viewer": "plant",
}


def read_password(prompt: str) -> str:
    if sys.stdin.isatty():
        first = getpass.getpass(prompt)
        if getpass.getpass("Repeat password: ") != first:
            raise SystemExit("Passwords do not match")
        return first
    line = sys.stdin.readline().rstrip("\r\n")
    if not line:
        raise SystemExit("No password on stdin")
    return line


async def _open(settings: Settings) -> tuple[Any, Any]:
    t = settings.tech
    engine = create_engine(
        settings.central_database_url.get_secret_value(),
        2,
        0,
        t.connect_timeout_seconds,
        t.pool_timeout_seconds,
    )
    if not await is_current(engine):
        await engine.dispose()
        raise SystemExit("The database is not at the expected migration. Run: alembic upgrade head")
    return engine, create_sessionmaker(engine)


async def create_super_admin(settings: Settings, ads_id: str, password: str) -> None:
    engine, maker = await _open(settings)
    try:
        async with maker() as session:
            minimum = await get_int(session, "auth.min_password_length")
            if len(password) < minimum:
                raise SystemExit(f"Password must have at least {minimum} characters")
            if await auth_service.user_exists(session, ads_id):
                raise SystemExit("A user with this ADS ID already exists")
            hasher = make_hasher(settings.tech.argon2)
            await auth_service.create_user_direct(
                session,
                hasher,
                ads_id=ads_id,
                password=password,
                roles=["super_admin"],
                scopes=[],
                full_name=None,
            )
    finally:
        await engine.dispose()


async def seed_test_users(settings: Settings, password: str) -> list[str]:
    engine, maker = await _open(settings)
    created: list[str] = []
    try:
        async with maker() as session:
            minimum = await get_int(session, "auth.min_password_length")
            if len(password) < minimum:
                raise SystemExit(f"Password must have at least {minimum} characters")
            await create_test_master(session, TEST_ZONE, TEST_REGION, TEST_PLANT, TEST_PLANT_NAME)
            await session.commit()
            hasher = make_hasher(settings.tech.argon2)
            for role, kind in TEST_ROLES.items():
                ads_id = f"test_{role}"
                if await auth_service.user_exists(session, ads_id):
                    continue
                scopes: list[auth_service.ScopeRow] = []
                if kind == "zone":
                    scopes = [("zone", None, TEST_ZONE)]
                elif kind == "plant":
                    scopes = [("plant", TEST_PLANT, None)]
                await auth_service.create_user_direct(
                    session, hasher, ads_id=ads_id, password=password, roles=[role], scopes=scopes,
                    full_name=f"Test {role}",
                )  # fmt: skip
                created.append(ads_id)
    finally:
        await engine.dispose()
    return created


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    admin = sub.add_parser("create-super-admin", help="Create the first Super Admin")
    admin.add_argument("--ads-id", required=True)
    sub.add_parser("seed-test-users", help="One test user per role (AUTH_MODE=local, not production)")
    args = parser.parse_args(argv)

    settings = get_settings()
    use_selector_loop_on_windows()
    if args.command == "seed-test-users" and (
        settings.auth_mode != "local" or settings.app_env == "production"
    ):
        print("seed-test-users works only with AUTH_MODE=local and not in production", file=sys.stderr)
        return 2
    try:
        if args.command == "create-super-admin":
            password = read_password("Password: ")
            asyncio.run(create_super_admin(settings, args.ads_id, password))
            print(f"Super Admin {args.ads_id.strip().lower()} created")
        else:
            password = read_password("Password for all test users: ")
            created = asyncio.run(seed_test_users(settings, password))
            print("Created: " + (", ".join(created) or "nothing, all test users exist"))
    except AppError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

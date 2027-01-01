"""Alembic environment. The URL comes from CENTRAL_DATABASE_URL (or -x url=...); never from alembic.ini."""

import os

from alembic import context
from sqlalchemy import create_engine

config = context.config


def _url() -> str:
    url = context.get_x_argument(as_dictionary=True).get("url") or os.environ["CENTRAL_DATABASE_URL"]
    return "postgresql+psycopg://" + url.split("://", 1)[1] if url.startswith("postgresql://") else url


def run_migrations_online() -> None:
    engine = create_engine(_url())
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=None)
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()

"""Run versioned PostgreSQL migrations."""

from os import environ

from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool


def run_migrations() -> None:
    if context.is_offline_mode():
        context.configure(dialect_name="postgresql")
        with context.begin_transaction():
            context.run_migrations()
        return

    url = environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("Set DATABASE_URL to a postgresql+psycopg connection URL")
    engine = create_engine(url, poolclass=NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection)
        with context.begin_transaction():
            context.run_migrations()


run_migrations()

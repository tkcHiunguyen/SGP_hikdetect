"""Alembic environment loading MySQL credentials from backend.config."""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from backend.db import models as _models  # noqa: F401
from backend.db.connection import Base, build_database_url, is_db_configured

alembic_config = context.config
if alembic_config.config_file_name is not None:
    fileConfig(alembic_config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Emit SQL scripts without opening a live MySQL connection."""
    url = build_database_url("mysql+pymysql") if is_db_configured() else "mysql+pymysql://"
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        compare_type=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations against the configured MySQL database."""
    if not is_db_configured():
        raise RuntimeError("MySQL is not configured. Set DB_HOST, DB_USER, DB_PASSWORD and DB_NAME in .env.")
    connectable = create_engine(
        build_database_url("mysql+pymysql"),
        poolclass=pool.NullPool,
    )
    try:
        with connectable.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                compare_type=True,
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

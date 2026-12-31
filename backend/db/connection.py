"""Async MySQL database engine, session factory and health checks."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from sqlalchemy import text
from sqlalchemy.engine import URL
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from .. import config

POOL_RECYCLE_SECONDS = 1800


class Base(DeclarativeBase):
    """Shared declarative base for future ORM table models."""


class DatabaseNotConfiguredError(RuntimeError):
    """Raised when a DB session is requested while MySQL is not configured."""


_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def is_db_configured() -> bool:
    """Return True when required MySQL connection settings are present."""
    return bool(config.DB_HOST and config.DB_USER and config.DB_NAME)


def build_database_url(drivername: str = "mysql+aiomysql") -> URL:
    """Build a safe SQLAlchemy MySQL URL without leaking credentials."""
    return URL.create(
        drivername=drivername,
        username=config.DB_USER,
        password=config.DB_PASSWORD,
        host=config.DB_HOST,
        port=config.DB_PORT,
        database=config.DB_NAME,
        query={"charset": "utf8mb4"},
    )


def init_db() -> AsyncEngine | None:
    """Create the shared async MySQL engine and session factory if configured."""
    global _engine, _session_factory
    if _engine is not None:
        return _engine
    if not is_db_configured():
        return None
    _engine = create_async_engine(
        build_database_url(),
        pool_pre_ping=True,
        pool_recycle=POOL_RECYCLE_SECONDS,
        pool_size=config.DB_POOL_SIZE,
        max_overflow=config.DB_MAX_OVERFLOW,
        connect_args={"connect_timeout": config.DB_CONNECT_TIMEOUT},
    )
    _session_factory = async_sessionmaker(_engine, expire_on_commit=False)
    return _engine


def current_engine() -> AsyncEngine | None:
    """Return the active AsyncEngine, or None if MySQL is not initialized."""
    return _engine


async def ping_db() -> tuple[bool, str | None]:
    """Verify MySQL connectivity with a lightweight SELECT 1 probe."""
    engine = _engine
    if engine is None:
        return False, "unconfigured"

    async def _probe() -> None:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))

    try:
        await asyncio.wait_for(_probe(), timeout=config.DB_CONNECT_TIMEOUT + 1)
    except (SQLAlchemyError, OSError, asyncio.TimeoutError) as exc:
        return False, str(exc) or exc.__class__.__name__
    return True, None


async def database_status() -> str:
    """Return 'connected', 'disconnected', or 'unconfigured' for health checks."""
    if _engine is None:
        return "unconfigured"
    ok, _ = await ping_db()
    return "connected" if ok else "disconnected"


async def get_db_session() -> AsyncIterator[AsyncSession]:
    """Yield an AsyncSession for FastAPI routes and repositories."""
    if _session_factory is None:
        raise DatabaseNotConfiguredError("MySQL database is not configured.")
    async with _session_factory() as session:
        yield session


async def close_db() -> None:
    """Dispose the shared async MySQL connection pool cleanly."""
    global _engine, _session_factory
    engine = _engine
    _engine = None
    _session_factory = None
    if engine is not None:
        await engine.dispose()

"""`Database` owns the engine and the session factory.

One `Database` is created at startup and handed to handlers through the
dispatcher (`dp["database"]`). Handlers, jobs and CLI commands open a
transaction explicitly:

    async with database.begin() as session:
        ...

Nothing below them opens its own transaction, so one handler call is one
transaction and any two services compose into a single atomic operation.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import URL, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings


class Database:
    def __init__(self, url: str | URL, **engine_options: Any) -> None:
        self.url = url
        # Creating the engine does not connect; the first query does.
        self.engine: AsyncEngine = create_async_engine(url, **engine_options)
        self.session_factory = async_sessionmaker(self.engine, expire_on_commit=False)

    def begin(self) -> Any:
        """A session inside a transaction: commits on exit, rolls back on error."""
        return self.session_factory.begin()

    async def ping(self) -> None:
        """Round-trip a trivial query on a pooled connection.

        Deliberately does not dispose the engine: tearing the pool down on every
        check is not a health check.
        """
        async with self.engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

    async def dispose(self) -> None:
        """Close every pooled connection. Only at shutdown."""
        await self.engine.dispose()

    async def create_all(self, metadata: Any) -> None:
        async with self.engine.begin() as connection:
            await connection.run_sync(metadata.create_all)

    async def drop_all(self, metadata: Any) -> None:
        async with self.engine.begin() as connection:
            await connection.run_sync(metadata.drop_all)


def create_database(url: str | None = None) -> Database:
    """The process-wide database, configured from settings. Call once, at startup."""
    return Database(
        url or settings.DATABASE_URL,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_recycle=settings.DB_POOL_RECYCLE,
        pool_pre_ping=True,  # notices a connection the server already dropped
        echo=settings.DB_ECHO,
    )


__all__ = ["AsyncSession", "Database", "create_database"]

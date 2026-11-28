"""The test database itself: reachable, and isolated per xdist worker."""

from __future__ import annotations

from sqlalchemy import text

from app.core.database import Database


async def test_database_answers(database: Database) -> None:
    await database.ping()


async def test_connections_use_the_workers_own_schema(
    database: Database, worker_schema: str
) -> None:
    async with database.begin() as session:
        assert await session.scalar(text("SELECT current_schema()")) == worker_schema


async def test_a_failed_transaction_rolls_back(database: Database) -> None:
    async with database.begin() as session:
        await session.execute(text("CREATE TABLE probes (id int)"))

    try:
        async with database.begin() as session:
            await session.execute(text("INSERT INTO probes VALUES (1)"))
            raise RuntimeError("abort")
    except RuntimeError:
        pass

    async with database.begin() as session:
        assert await session.scalar(text("SELECT count(*) FROM probes")) == 0

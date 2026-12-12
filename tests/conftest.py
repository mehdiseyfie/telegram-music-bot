"""Shared fixtures.

The important one is `database`. Tests run under `pytest-xdist`, and each
worker gets its own postgres *schema* rather than its own database: creating a
schema is cheap, dropping it is one statement, and the workers cannot see each
other's rows.

`dispatcher` is the real dispatcher from `app.bot`, wired to that database, an
in-process cache, `FakeSpotify`, and a bot whose session records Bot API calls instead of
making them. Feed it updates with `await dispatcher.feed_update(bot, update)`.
"""

from __future__ import annotations

import importlib
import os
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import pytest
import pytest_asyncio
from aiogram import Bot, Dispatcher
from sqlalchemy import text

# Point the settings at the test env file *before* anything imports the app,
# which is when settings are read. Real environment variables still take
# precedence, so CI can override any of it.
os.environ.setdefault("ENV_FILE", str(Path(__file__).parent / ".test.env"))

# Everything below is imported after ENV_FILE is set, on purpose.
from app.bot import create_bot, create_dispatcher
from app.catalog.similarity import SimilaritySources
from app.core.config import MODEL_MODULES, settings
from app.core.database import Database, SQLBase
from app.core.jobs import JobRunner
from tests.fakes import (
    FakeDeezer,
    FakeRateLimiter,
    FakeReccoBeats,
    FakeSpotify,
    MockCacheBackend,
    RecordingSession,
)

for _module_path in MODEL_MODULES:
    importlib.import_module(_module_path)


@pytest.fixture(scope="session")
def worker_schema(worker_id: str) -> str:
    """An isolated postgres schema per xdist worker (`gw0`, `gw1`, ... / `master`)."""
    return f"pytest_{worker_id}"


@pytest_asyncio.fixture
async def database(worker_schema: str) -> AsyncIterator[Database]:
    db = Database(
        settings.TEST_DATABASE_URL,
        # Every connection this engine hands out resolves unqualified table
        # names inside the worker's own schema, so the code under test needs to
        # know nothing about the isolation.
        connect_args={"server_settings": {"search_path": worker_schema}},
    )
    try:
        async with db.engine.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS "{worker_schema}" CASCADE'))
            await conn.execute(text(f'CREATE SCHEMA "{worker_schema}"'))
            await conn.run_sync(SQLBase.metadata.create_all)
        yield db
    finally:
        await db.dispose()


@pytest.fixture
def cache() -> MockCacheBackend:
    return MockCacheBackend()


@pytest.fixture
def rate_limiter() -> FakeRateLimiter:
    return FakeRateLimiter()


@pytest.fixture
def spotify() -> FakeSpotify:
    return FakeSpotify()


@pytest.fixture
def deezer() -> FakeDeezer:
    return FakeDeezer()


@pytest.fixture
def reccobeats() -> FakeReccoBeats:
    return FakeReccoBeats()


@pytest.fixture
def similarity(
    deezer: FakeDeezer, reccobeats: FakeReccoBeats, cache: MockCacheBackend
) -> SimilaritySources:
    return SimilaritySources(deezer=deezer, reccobeats=reccobeats, cache=cache)


@pytest_asyncio.fixture
async def jobs() -> AsyncIterator[JobRunner]:
    """The real runner. `await jobs.wait_idle()` lets a test see a job's outcome."""
    runner = JobRunner(concurrency=4)
    yield runner
    await runner.shutdown(timeout=5)


@pytest.fixture
def telegram() -> RecordingSession:
    """The bot's session: `telegram.sent(SendMessage)` is what the bot said."""
    return RecordingSession()


@pytest.fixture
def bot(telegram: RecordingSession) -> Bot:
    return create_bot(session=telegram)


@pytest.fixture
def make_dispatcher(
    database: Database,
    cache: MockCacheBackend,
    spotify: FakeSpotify,
    similarity: SimilaritySources,
    jobs: JobRunner,
    rate_limiter: FakeRateLimiter,
) -> Callable[..., Dispatcher]:
    """Build the dispatcher with this test's fakes; `channel=` turns the membership
    gate on. Settings read at build time (rate limits) can be monkeypatched first."""

    def build(*, channel: str | None = None) -> Dispatcher:
        return create_dispatcher(
            database=database,
            cache=cache,
            spotify=spotify,
            similarity=similarity,
            jobs=jobs,
            rate_limiter=rate_limiter,
            channel=channel,
        )

    return build


@pytest.fixture
def dispatcher(make_dispatcher: Callable[..., Dispatcher]) -> Dispatcher:
    """The bot as it runs, minus the membership gate."""
    return make_dispatcher()

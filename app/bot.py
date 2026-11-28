"""Assembles the bot.

This is the only module that knows the full router and middleware map. Domain
modules export a plain `Router` and never include each other's routers, so the
shape of the bot is readable in one place.

The process-wide dependencies -- `database`, `cache`, later `spotify` and
`jobs` -- are created once in `run_polling` and stored on the dispatcher.
aiogram passes them to every handler and middleware that names them as a
keyword argument, the way FastAPI passes `Depends(...)` values; tests put fakes
in the same slots.
"""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.session.base import BaseSession
from aiogram.enums import ParseMode

from app.core.cache import CacheBackend, create_cache
from app.core.config import settings
from app.core.database import Database, create_database
from app.core.logger import initialize_logging
from app.menu.handlers import router as menu_router

logger = logging.getLogger(__name__)

DB_CONNECT_RETRIES = 5
DB_CONNECT_BACKOFF_SECONDS = 1


class DatabaseUnavailableError(RuntimeError):
    """The database could not be reached at startup."""


def create_bot(session: BaseSession | None = None) -> Bot:
    """The Bot API client. HTML is the default parse mode, so every view must
    escape text it did not write itself (track and artist names)."""
    settings.require("TELEGRAM_BOT_TOKEN")
    if session is None:
        session = AiohttpSession(proxy=settings.TELEGRAM_PROXY_URL or None)
    return Bot(
        token=settings.TELEGRAM_BOT_TOKEN.get_secret_value(),
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )


def create_dispatcher(*, database: Database, cache: CacheBackend) -> Dispatcher:
    dispatcher = Dispatcher()
    dispatcher["database"] = database
    dispatcher["cache"] = cache

    dispatcher.include_router(menu_router)
    return dispatcher


async def wait_for_database(database: Database) -> None:
    for attempt in range(1, DB_CONNECT_RETRIES + 1):
        try:
            await database.ping()
            return
        except OSError:
            logger.warning(
                "database not reachable (attempt %s/%s), retrying", attempt, DB_CONNECT_RETRIES
            )
            await asyncio.sleep(DB_CONNECT_BACKOFF_SECONDS)
    raise DatabaseUnavailableError(f"database unreachable after {DB_CONNECT_RETRIES} attempts")


async def run_polling() -> None:
    """Run the bot until interrupted, then release every connection."""
    initialize_logging()

    bot = create_bot()
    database = create_database()
    try:
        await wait_for_database(database)
        cache = await create_cache()
        try:
            dispatcher = create_dispatcher(database=database, cache=cache)
            logger.info("starting long polling")
            # Updates run as concurrent tasks (aiogram's default); the limit
            # keeps them from queueing up behind an exhausted database pool.
            await dispatcher.start_polling(
                bot,
                handle_as_tasks=True,
                tasks_concurrency_limit=settings.UPDATE_CONCURRENCY_LIMIT,
            )
        finally:
            await cache.close()
    finally:
        await database.dispose()
        await bot.session.close()

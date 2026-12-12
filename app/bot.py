"""Assembles the bot.

This is the only module that knows the full router and middleware map. Domain
handler modules export a `create_router()` factory and never include each
other's routers, so the shape of the bot is readable in one place.

The process-wide dependencies -- `database`, `cache`, `spotify`, `similarity` and `jobs` -- are created once in `run_polling` and stored on the dispatcher.
aiogram passes them to every handler and middleware that names them as a
keyword argument, the way FastAPI passes `Depends(...)` values; tests put fakes
in the same slots.
"""

from __future__ import annotations

import asyncio
import datetime
import logging
from contextlib import AsyncExitStack, suppress
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.session.base import BaseSession
from aiogram.enums import ParseMode

from app.catalog import handlers as catalog_handlers
from app.catalog.similarity import SimilaritySources
from app.core.cache import CacheBackend, RedisBackend, create_redis
from app.core.config import ConfigurationError, settings
from app.core.database import Database, create_database
from app.core.heartbeat import beat_forever
from app.core.jobs import JobRunner
from app.core.logger import initialize_logging
from app.core.ratelimit import RateLimiter, RedisRateLimiter
from app.errors import on_error
from app.integrations.deezer import create_deezer_client
from app.integrations.reccobeats import create_reccobeats_client
from app.integrations.spotify import SpotifyClient, create_spotify_client
from app.menu import fallback as menu_fallback
from app.menu import handlers as menu_handlers
from app.middlewares import ContextMiddleware, UserMiddleware
from app.middlewares.rate_limit import RateLimitMiddleware
from app.middlewares.subscription import SubscriptionMiddleware
from app.playlists import handlers as playlists_handlers
from app.playlists.services import fail_stuck_playlists
from app.subscription import handlers as subscription_handlers
from app.users import handlers as users_handlers

logger = logging.getLogger(__name__)

DB_CONNECT_RETRIES = 5
DB_CONNECT_BACKOFF_SECONDS = 1
# How long a running playlist build may take to finish once the bot is stopping.
JOB_SHUTDOWN_TIMEOUT_SECONDS = 30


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


async def resolve_bot_username(bot: Bot) -> str:
    """The bot's username, as Telegram knows it.

    Links and texts name the bot, and a username copied from someone else's
    `.env` would send users to their bot, so a configured `BOT_USERNAME` must
    match the token. This is also the first call made with the token: a revoked
    or mistyped one stops the bot here, before anything else starts.
    """
    me = await bot.get_me()
    if not me.username:
        raise ConfigurationError("Telegram returned no username for this bot token")
    configured = settings.BOT_USERNAME.removeprefix("@")
    if configured and configured.lower() != me.username.lower():
        raise ConfigurationError(
            f"BOT_USERNAME is @{configured}, but the token belongs to @{me.username}"
        )
    return me.username


def create_dispatcher(
    *,
    database: Database,
    cache: CacheBackend,
    spotify: SpotifyClient,
    similarity: SimilaritySources,
    jobs: JobRunner,
    rate_limiter: RateLimiter,
    channel: str | None,
) -> Dispatcher:
    """`channel`: only its members may use the bot; None lets everyone in."""
    dispatcher = Dispatcher()
    dispatcher["database"] = database
    dispatcher["cache"] = cache
    dispatcher["spotify"] = spotify
    dispatcher["similarity"] = similarity
    dispatcher["jobs"] = jobs
    dispatcher["channel"] = channel

    # Outer middlewares run in registration order, after aiogram's own
    # (ErrorsMiddleware first, so a failure in ours still reaches `on_error`).
    dispatcher.update.outer_middleware(ContextMiddleware())
    # Before `user`: a flood never reaches the database.
    dispatcher.update.outer_middleware(
        RateLimitMiddleware(
            limiter=rate_limiter,
            limit=settings.RATE_LIMIT_CALLS,
            inline_limit=settings.RATE_LIMIT_INLINE_CALLS,
            window_seconds=settings.RATE_LIMIT_WINDOW_SECONDS,
        )
    )
    dispatcher.update.outer_middleware(UserMiddleware())
    # After `user`: the join prompt is shown in the user's language.
    if channel:
        dispatcher.update.outer_middleware(SubscriptionMiddleware(channel=channel))
    dispatcher.errors.register(on_error)

    # Routers are tried in this order; the fallback must stay last. Each is
    # built fresh: aiogram attaches a router to exactly one parent.
    dispatcher.include_routers(
        subscription_handlers.create_router(),
        users_handlers.create_router(),
        playlists_handlers.create_router(),
        catalog_handlers.create_router(),  # before menu: `/start <payload>` is a deep link
        menu_handlers.create_router(),
        menu_fallback.create_router(),
    )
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
    """Run the bot until interrupted, then release everything in reverse order:
    background jobs first (they still use the bot, Spotify and the database)."""
    initialize_logging()

    if settings.CHANNEL_USERNAME:
        # A public "@name" channel has it derived; a private one must set it.
        settings.require("CHANNEL_INVITE_LINK")

    async with AsyncExitStack() as stack:
        bot = create_bot()
        stack.push_async_callback(bot.session.close)
        # Set once, before any update is handled; nothing reads it earlier.
        settings.BOT_USERNAME = await resolve_bot_username(bot)
        logger.info("running as @%s", settings.BOT_USERNAME)
        spotify = create_spotify_client()
        stack.push_async_callback(spotify.close)
        database = create_database()
        stack.push_async_callback(database.dispose)

        await wait_for_database(database)
        redis = await create_redis()
        stack.push_async_callback(redis.aclose)
        cache = RedisBackend(redis)
        rate_limiter = RedisRateLimiter(redis)
        similarity = SimilaritySources(
            deezer=create_deezer_client(cache),
            reccobeats=create_reccobeats_client(cache),
            cache=cache,
        )
        stack.push_async_callback(similarity.close)

        # Jobs live in this process, so nothing from a previous run is still
        # building: release every playlist it left in flight.
        async with database.begin() as session:
            await fail_stuck_playlists(session=session, older_than=datetime.timedelta(0))

        jobs = JobRunner(concurrency=settings.PLAYLIST_BUILD_CONCURRENCY)
        stack.push_async_callback(jobs.shutdown, timeout=JOB_SHUTDOWN_TIMEOUT_SECONDS)

        heartbeat = asyncio.create_task(
            beat_forever(
                Path(settings.HEARTBEAT_FILE), interval=settings.HEARTBEAT_INTERVAL_SECONDS
            ),
            name="heartbeat",
        )
        stack.push_async_callback(_cancel, heartbeat)

        dispatcher = create_dispatcher(
            database=database,
            cache=cache,
            spotify=spotify,
            similarity=similarity,
            jobs=jobs,
            rate_limiter=rate_limiter,
            channel=settings.CHANNEL_USERNAME or None,
        )
        logger.info("starting long polling")
        # Updates run as concurrent tasks (aiogram's default); the limit
        # keeps them from queueing up behind an exhausted database pool.
        await dispatcher.start_polling(
            bot,
            handle_as_tasks=True,
            tasks_concurrency_limit=settings.UPDATE_CONCURRENCY_LIMIT,
        )


async def _cancel(task: asyncio.Task[None]) -> None:
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task

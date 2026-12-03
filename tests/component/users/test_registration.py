"""The `user` middleware: every sender gets exactly one row, created on first contact."""

from __future__ import annotations

from aiogram import Bot, Dispatcher
from aiogram.methods import SendMessage

from app.core.database import Database
from app.i18n import Language, t
from app.users.cache import UserContext, get_cached_user, user_cache_key
from tests.fakes import (
    MockCacheBackend,
    RecordingSession,
    callback_update,
    make_user,
    message_update,
)
from tests.helpers import create_user, users_with_telegram_id


async def test_first_contact_creates_the_user_in_their_telegram_language(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession, database: Database
) -> None:
    user = make_user(user_id=10, username="dave", language_code="fa-IR")

    await dispatcher.feed_update(bot, message_update("/start", user=user))

    [row] = await users_with_telegram_id(database, 10)
    assert (row.username, row.language) == ("dave", "fa")
    [reply] = telegram.sent(SendMessage)
    assert reply.text == t("menu.title", Language.FA)


async def test_repeated_contact_never_duplicates_the_user(
    dispatcher: Dispatcher, bot: Bot, database: Database, cache: MockCacheBackend
) -> None:
    user = make_user(user_id=11)

    await dispatcher.feed_update(bot, message_update("/start", user=user, update_id=1))
    await cache.clear(key=user_cache_key(11))  # force the next update back to the database
    await dispatcher.feed_update(bot, message_update("/start", user=user, update_id=2))
    await dispatcher.feed_update(bot, callback_update("m:home", user=user, update_id=3))

    assert len(await users_with_telegram_id(database, 11)) == 1


async def test_any_entry_path_registers_the_user(
    dispatcher: Dispatcher, bot: Bot, database: Database
) -> None:
    """A button press can be someone's first update (docs/REVIEW.md #15)."""
    await dispatcher.feed_update(bot, callback_update("m:home", user=make_user(user_id=12)))

    assert len(await users_with_telegram_id(database, 12)) == 1


async def test_a_returning_user_keeps_the_language_they_chose(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession, database: Database
) -> None:
    await create_user(database, telegram_id=13, language=Language.FA)

    # Their Telegram app is now set to English; their choice of Persian stands.
    await dispatcher.feed_update(
        bot, message_update("/menu", user=make_user(user_id=13, language_code="en"))
    )

    [reply] = telegram.sent(SendMessage)
    assert reply.text == t("menu.title", Language.FA)
    [row] = await users_with_telegram_id(database, 13)
    assert row.language == "fa"


async def test_a_new_username_is_picked_up_on_the_next_cache_miss(
    dispatcher: Dispatcher, bot: Bot, database: Database
) -> None:
    await create_user(database, telegram_id=14, username="old_name")

    await dispatcher.feed_update(
        bot, message_update("/menu", user=make_user(user_id=14, username="new_name"))
    )

    [row] = await users_with_telegram_id(database, 14)
    assert row.username == "new_name"


async def test_the_user_is_cached_after_first_contact(
    dispatcher: Dispatcher, bot: Bot, database: Database, cache: MockCacheBackend
) -> None:
    await dispatcher.feed_update(bot, message_update("/start", user=make_user(user_id=15)))

    [row] = await users_with_telegram_id(database, 15)
    assert await get_cached_user(cache, 15) == UserContext.from_user(row)


class BrokenCache(MockCacheBackend):
    async def get(self, key: str) -> str | None:
        raise ConnectionError("redis down")

    async def set(self, key: str, value: str, expire: int | None = None) -> bool:
        raise ConnectionError("redis down")


async def test_the_bot_keeps_working_when_the_cache_is_down(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession, database: Database
) -> None:
    dispatcher["cache"] = BrokenCache()

    await dispatcher.feed_update(bot, message_update("/start", user=make_user(user_id=16)))

    assert len(await users_with_telegram_id(database, 16)) == 1
    assert len(telegram.sent(SendMessage)) == 1

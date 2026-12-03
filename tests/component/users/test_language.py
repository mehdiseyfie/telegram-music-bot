"""Choosing a language: persisted, applied at once, and never undone by the cache."""

from __future__ import annotations

from aiogram import Bot, Dispatcher
from aiogram.methods import AnswerCallbackQuery, EditMessageText, SendMessage

from app.core.database import Database
from app.i18n import Language, t
from app.menu.callbacks import MenuAction, MenuCB
from app.users.cache import get_cached_user, user_cache_key
from app.users.callbacks import LanguageCB
from tests.fakes import (
    MockCacheBackend,
    RecordingSession,
    callback_update,
    make_user,
    message_update,
)
from tests.helpers import button_data, users_with_telegram_id

ALICE = make_user(user_id=20, language_code="en")
CHOOSE_FA = LanguageCB(language=Language.FA).pack()


async def test_the_picker_offers_both_languages(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession
) -> None:
    await dispatcher.feed_update(bot, message_update("/language", user=ALICE))

    [reply] = telegram.sent(SendMessage)
    assert reply.text == t("language.prompt", Language.EN)
    assert CHOOSE_FA in button_data(reply.reply_markup)


async def test_the_menu_button_opens_the_picker_in_place(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession
) -> None:
    await dispatcher.feed_update(
        bot, callback_update(MenuCB(action=MenuAction.LANGUAGE).pack(), user=ALICE)
    )

    [edit] = telegram.sent(EditMessageText)
    assert edit.text == t("language.prompt", Language.EN)


async def test_choosing_a_language_saves_it_and_answers_in_it(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession, database: Database
) -> None:
    await dispatcher.feed_update(bot, callback_update(CHOOSE_FA, user=ALICE))

    [row] = await users_with_telegram_id(database, 20)
    assert row.language == "fa"
    [answer] = telegram.sent(AnswerCallbackQuery)
    assert answer.text == t("language.changed", Language.FA)
    [edit] = telegram.sent(EditMessageText)
    assert edit.text == t("menu.title", Language.FA)


async def test_the_choice_is_not_undone_by_a_stale_cache(
    dispatcher: Dispatcher,
    bot: Bot,
    telegram: RecordingSession,
    cache: MockCacheBackend,
) -> None:
    """docs/REVIEW.md #5: the legacy bot kept serving the old language from redis."""
    await dispatcher.feed_update(bot, message_update("/menu", user=ALICE, update_id=1))
    assert (await get_cached_user(cache, 20)).language is Language.EN  # type: ignore[union-attr]

    await dispatcher.feed_update(bot, callback_update(CHOOSE_FA, user=ALICE, update_id=2))
    await dispatcher.feed_update(bot, message_update("/menu", user=ALICE, update_id=3))

    assert telegram.sent(SendMessage)[-1].text == t("menu.title", Language.FA)
    assert (await get_cached_user(cache, 20)).language is Language.FA  # type: ignore[union-attr]


async def test_the_choice_survives_an_empty_cache(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession, cache: MockCacheBackend
) -> None:
    await dispatcher.feed_update(bot, callback_update(CHOOSE_FA, user=ALICE, update_id=1))
    await cache.clear(key=user_cache_key(20))

    await dispatcher.feed_update(bot, message_update("/menu", user=ALICE, update_id=2))

    assert telegram.sent(SendMessage)[-1].text == t("menu.title", Language.FA)


async def test_an_unsupported_language_is_ignored(
    dispatcher: Dispatcher, bot: Bot, database: Database
) -> None:
    """Hand-crafted callback data (docs/REVIEW.md #27) never reaches the database."""
    await dispatcher.feed_update(bot, callback_update("lang:de", user=ALICE))

    [row] = await users_with_telegram_id(database, 20)
    assert row.language == "en"

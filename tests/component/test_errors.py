"""Failures become a message in the user's language, never silence or a traceback."""

from __future__ import annotations

import logging

import pytest
import sqlalchemy as sa
from aiogram import Bot, Dispatcher
from aiogram.methods import AnswerCallbackQuery, SendMessage

from app.core.database import Database
from app.i18n import Language, t
from app.menu import handlers as menu_handlers
from app.users.callbacks import LanguageCB
from app.users.models import User
from tests.fakes import RecordingSession, callback_update, make_user, message_update


def explode(*args: object, **kwargs: object) -> None:
    raise RuntimeError("SELECT secret FROM somewhere")


async def test_an_unexpected_error_gets_a_generic_apology(
    monkeypatch: pytest.MonkeyPatch,
    dispatcher: Dispatcher,
    bot: Bot,
    telegram: RecordingSession,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(menu_handlers, "main_menu", explode)

    with caplog.at_level(logging.ERROR, logger="app.errors"):
        await dispatcher.feed_update(
            bot, message_update("/menu", user=make_user(language_code="fa"))
        )

    [reply] = telegram.sent(SendMessage)
    assert reply.text == t("errors.generic", Language.FA)
    assert "secret" not in reply.text
    assert any(record.exc_info for record in caplog.records)  # the traceback is logged


async def test_a_broken_rule_is_explained_in_the_users_language(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession, database: Database
) -> None:
    """The cached user outlives their row: changing language raises UserNotFoundError."""
    user = make_user(user_id=30, language_code="fa")
    await dispatcher.feed_update(bot, message_update("/start", user=user, update_id=1))
    async with database.begin() as session:
        await session.execute(sa.delete(User).where(User.telegram_id == 30))

    await dispatcher.feed_update(
        bot, callback_update(LanguageCB(language=Language.EN).pack(), user=user, update_id=2)
    )

    [answer] = telegram.sent(AnswerCallbackQuery)
    assert answer.text == t("errors.user_not_found", Language.FA)
    assert answer.show_alert is True


async def test_a_database_outage_still_gets_an_answer(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession
) -> None:
    """Registration fails inside the middleware, before any handler runs."""
    unreachable = Database("postgresql+asyncpg://nobody:nothing@127.0.0.1:9/none")
    dispatcher["database"] = unreachable
    try:
        await dispatcher.feed_update(
            bot, message_update("/start", user=make_user(user_id=31, language_code="fa"))
        )
    finally:
        await unreachable.dispose()

    [reply] = telegram.sent(SendMessage)
    assert reply.text == t("errors.generic", Language.FA)  # language from Telegram, no row needed

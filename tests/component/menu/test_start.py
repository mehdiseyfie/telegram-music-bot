"""Component tests: the real dispatcher, updates in, Bot API calls out."""

from __future__ import annotations

from aiogram import Bot, Dispatcher
from aiogram.methods import SendMessage

from app.menu.handlers import PLACEHOLDER_GREETING
from tests.fakes import RecordingSession, make_user, message_update


async def test_start_replies_in_the_users_chat(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession
) -> None:
    await dispatcher.feed_update(bot, message_update("/start", user=make_user(user_id=77)))

    [reply] = telegram.sent(SendMessage)
    assert reply.chat_id == 77
    assert reply.text == PLACEHOLDER_GREETING


async def test_plain_text_is_not_answered_yet(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession
) -> None:
    """Phase 2 adds the main-menu fallback; until then nothing handles text."""
    await dispatcher.feed_update(bot, message_update("hello"))

    assert telegram.requests == []

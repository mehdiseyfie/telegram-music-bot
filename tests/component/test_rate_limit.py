"""The rate-limit middleware, through the real dispatcher, with FakeRateLimiter."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from aiogram import Bot, Dispatcher
from aiogram.methods import AnswerCallbackQuery, AnswerInlineQuery, SendMessage

from app.core.config import settings
from app.i18n import Language, t
from tests.fakes import (
    FakeRateLimiter,
    RecordingSession,
    callback_update,
    inline_update,
    make_user,
    message_update,
)

USER = make_user(user_id=60, language_code="fa")


@pytest.fixture
def tight(
    monkeypatch: pytest.MonkeyPatch, make_dispatcher: Callable[..., Dispatcher]
) -> Dispatcher:
    """Two updates per minute, three inline queries."""
    monkeypatch.setattr(settings, "RATE_LIMIT_CALLS", 2)
    monkeypatch.setattr(settings, "RATE_LIMIT_INLINE_CALLS", 3)
    monkeypatch.setattr(settings, "RATE_LIMIT_WINDOW_SECONDS", 60)
    return make_dispatcher()


async def send(dispatcher: Dispatcher, bot: Bot, n: int, *, start: int = 1) -> None:
    for update_id in range(start, start + n):
        await dispatcher.feed_update(bot, message_update("/menu", user=USER, update_id=update_id))


async def test_updates_over_the_limit_are_dropped_with_one_warning(
    tight: Dispatcher, bot: Bot, telegram: RecordingSession
) -> None:
    await send(tight, bot, 5)

    texts = [m.text for m in telegram.sent(SendMessage)]
    assert texts == [
        t("menu.title", Language.FA),
        t("menu.title", Language.FA),
        t("errors.rate_limited", Language.FA, seconds=60),  # told once, not three times
    ]


async def test_exactly_the_limit_is_allowed(
    tight: Dispatcher, bot: Bot, telegram: RecordingSession
) -> None:
    """The legacy limiter let `limit + 1` through."""
    await send(tight, bot, 2)

    assert len(telegram.sent(SendMessage)) == 2


async def test_a_blocked_user_is_let_back_in_when_the_window_moves_on(
    tight: Dispatcher, bot: Bot, telegram: RecordingSession, rate_limiter: FakeRateLimiter
) -> None:
    """Blocked requests are not recorded, so tapping on does not extend the block."""
    await send(tight, bot, 2)
    rate_limiter.advance(30)
    await send(tight, bot, 3, start=3)  # blocked, and not counted
    rate_limiter.advance(31)  # the first two have left the window

    await send(tight, bot, 1, start=10)

    assert telegram.sent(SendMessage)[-1].text == t("menu.title", Language.FA)


async def test_blocked_button_presses_still_stop_spinning(
    tight: Dispatcher, bot: Bot, telegram: RecordingSession
) -> None:
    for update_id in range(1, 5):
        await tight.feed_update(bot, callback_update("m:home", user=USER, update_id=update_id))

    answers = telegram.sent(AnswerCallbackQuery)
    assert len(answers) == 4  # every press answered exactly once
    blocked = answers[2:]
    assert blocked[0].show_alert is True and blocked[0].text
    assert blocked[1].text is None


async def test_inline_queries_have_their_own_budget(
    tight: Dispatcher, bot: Bot, telegram: RecordingSession
) -> None:
    await send(tight, bot, 3)  # the update budget is spent

    await tight.feed_update(bot, inline_update("genre: rock", user=USER, update_id=20))

    assert len(telegram.sent(AnswerInlineQuery)) == 1


async def test_a_limiter_outage_lets_everything_through(
    tight: Dispatcher, bot: Bot, telegram: RecordingSession, rate_limiter: FakeRateLimiter
) -> None:
    rate_limiter.broken = True

    await send(tight, bot, 4)

    assert len(telegram.sent(SendMessage)) == 4


async def test_users_are_limited_separately(
    tight: Dispatcher, bot: Bot, telegram: RecordingSession
) -> None:
    await send(tight, bot, 3)
    other = make_user(user_id=61)

    await tight.feed_update(bot, message_update("/menu", user=other, update_id=50))

    assert telegram.sent(SendMessage)[-1].chat_id == 61

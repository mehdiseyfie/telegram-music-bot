"""The membership gate, through the real dispatcher with the gate turned on."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import (
    AnswerCallbackQuery,
    AnswerInlineQuery,
    EditMessageText,
    GetChatMember,
    SendMessage,
)
from aiogram.types import ChatMemberLeft, ChatMemberMember

from app.core.config import settings
from app.i18n import Language, t
from app.subscription.callbacks import CheckMembershipCB
from app.subscription.membership import MEMBER_TTL, NON_MEMBER_TTL
from tests.fakes import (
    MockCacheBackend,
    RecordingSession,
    callback_update,
    inline_update,
    make_user,
    message_update,
)
from tests.helpers import button_data

CHANNEL = "@test_channel"
USER = make_user(user_id=70)
CHECK_AGAIN = CheckMembershipCB().pack()


class Channel:
    """Who is in the channel, as Telegram would answer `getChatMember`."""

    def __init__(self, telegram: RecordingSession) -> None:
        self.members: set[int] = set()
        self.broken = False
        telegram.respond(GetChatMember, self.answer)

    def answer(self, bot: Bot, method: GetChatMember) -> object:
        if self.broken:
            raise TelegramBadRequest(
                method=method, message="Bad Request: member list is inaccessible"
            )
        user = make_user(user_id=method.user_id)
        if method.user_id in self.members:
            return ChatMemberMember(user=user)
        return ChatMemberLeft(user=user)


@pytest.fixture
def channel(telegram: RecordingSession) -> Channel:
    return Channel(telegram)


@pytest.fixture
def gated(make_dispatcher: Callable[..., Dispatcher]) -> Dispatcher:
    return make_dispatcher(channel=CHANNEL)


async def test_a_member_uses_the_bot(
    gated: Dispatcher, bot: Bot, telegram: RecordingSession, channel: Channel
) -> None:
    channel.members.add(70)

    await gated.feed_update(bot, message_update("/menu", user=USER))

    assert telegram.sent(SendMessage)[-1].text == t("menu.title", Language.EN)
    [check] = telegram.sent(GetChatMember)
    assert check.chat_id == CHANNEL


async def test_a_non_member_is_asked_to_join(
    gated: Dispatcher, bot: Bot, telegram: RecordingSession, channel: Channel
) -> None:
    await gated.feed_update(bot, message_update("/menu", user=USER))

    [prompt] = telegram.sent(SendMessage)
    assert prompt.text == t("subscription.required", Language.EN)
    join, check = (row[0] for row in prompt.reply_markup.inline_keyboard)
    assert join.url == settings.CHANNEL_INVITE_LINK
    assert check.callback_data == CHECK_AGAIN


async def test_a_non_members_button_press_is_answered_exactly_once(
    gated: Dispatcher, bot: Bot, telegram: RecordingSession, channel: Channel
) -> None:
    """docs/REVIEW.md #18: the legacy bot answered twice and Telegram rejected the second."""
    await gated.feed_update(bot, callback_update("m:genres", user=USER))

    assert len(telegram.sent(AnswerCallbackQuery)) == 1
    [edit] = telegram.sent(EditMessageText)
    assert edit.text == t("subscription.required", Language.EN)


async def test_a_non_members_inline_query_offers_a_way_in(
    gated: Dispatcher, bot: Bot, telegram: RecordingSession, channel: Channel
) -> None:
    await gated.feed_update(bot, inline_update("genre: rock", user=USER))

    [answer] = telegram.sent(AnswerInlineQuery)
    assert answer.results == []
    assert answer.is_personal is True and answer.cache_time == 0
    assert answer.button.start_parameter == "join"


async def test_answers_are_cached_longer_for_members(
    gated: Dispatcher,
    bot: Bot,
    telegram: RecordingSession,
    channel: Channel,
    cache: MockCacheBackend,
) -> None:
    member, stranger = make_user(user_id=71), make_user(user_id=72)
    channel.members.add(71)

    for update_id, user in enumerate([member, member, stranger, stranger], start=1):
        await gated.feed_update(bot, message_update("/menu", user=user, update_id=update_id))

    assert [c.user_id for c in telegram.sent(GetChatMember)] == [71, 72]  # once each
    assert cache.ttls["membership:71"] == MEMBER_TTL
    assert cache.ttls["membership:72"] == NON_MEMBER_TTL


async def test_ive_joined_checks_again_without_the_cache(
    gated: Dispatcher, bot: Bot, telegram: RecordingSession, channel: Channel
) -> None:
    await gated.feed_update(bot, message_update("/menu", user=USER, update_id=1))
    await gated.feed_update(bot, callback_update(CHECK_AGAIN, user=USER, update_id=2))
    not_yet = telegram.sent(AnswerCallbackQuery)[-1]
    assert (not_yet.text, not_yet.show_alert) == (t("subscription.not_yet", Language.EN), True)

    channel.members.add(70)  # they join; the cached "no" has not expired
    await gated.feed_update(bot, callback_update(CHECK_AGAIN, user=USER, update_id=3))

    assert telegram.sent(AnswerCallbackQuery)[-1].text == t("subscription.thanks", Language.EN)
    assert telegram.sent(EditMessageText)[-1].text == t("menu.title", Language.EN)
    await gated.feed_update(bot, message_update("/menu", user=USER, update_id=4))
    assert telegram.sent(SendMessage)[-1].text == t("menu.title", Language.EN)


async def test_telegram_errors_let_an_unknown_user_through(
    gated: Dispatcher, bot: Bot, telegram: RecordingSession, channel: Channel
) -> None:
    """Fail open (decision D2): one API hiccup must not lock everyone out."""
    channel.broken = True

    await gated.feed_update(bot, message_update("/menu", user=USER))

    assert telegram.sent(SendMessage)[-1].text == t("menu.title", Language.EN)


async def test_telegram_errors_keep_the_last_known_answer(
    gated: Dispatcher,
    bot: Bot,
    telegram: RecordingSession,
    channel: Channel,
    cache: MockCacheBackend,
) -> None:
    await gated.feed_update(bot, message_update("/menu", user=USER, update_id=1))  # "no"
    await cache.delete("membership:70")  # the short answer expires; the last known stays
    channel.broken = True

    await gated.feed_update(bot, message_update("/menu", user=USER, update_id=2))

    assert telegram.sent(SendMessage)[-1].text == t("subscription.required", Language.EN)


async def test_the_gate_is_off_without_a_channel(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession
) -> None:
    await dispatcher.feed_update(bot, message_update("/menu", user=USER))

    assert telegram.sent(GetChatMember) == []
    assert telegram.sent(SendMessage)[-1].text == t("menu.title", Language.EN)


async def test_the_join_prompt_buttons_fit(gated: Dispatcher) -> None:
    from app.subscription.views import join_prompt_view

    _, keyboard = join_prompt_view(Language.FA)

    assert button_data(keyboard) == [None, CHECK_AGAIN]

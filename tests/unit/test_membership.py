"""Which chat member statuses count as "in the channel"."""

from __future__ import annotations

import datetime

import pytest
from aiogram.types import (
    ChatMemberAdministrator,
    ChatMemberBanned,
    ChatMemberLeft,
    ChatMemberMember,
    ChatMemberOwner,
    ChatMemberRestricted,
)

from app.subscription.membership import is_member
from tests.fakes import MockCacheBackend, make_user

USER = make_user(user_id=1)
FOREVER = datetime.datetime(2100, 1, 1, tzinfo=datetime.UTC)


class StubBot:
    def __init__(self, member: object) -> None:
        self.member = member

    async def get_chat_member(self, *, chat_id: str, user_id: int) -> object:
        return self.member


def construct(member_type: type, **values: object) -> object:
    """Without validation: these types grow a required field with each Bot API
    release, and only `status` and `is_member` matter here."""
    return member_type.model_construct(user=USER, **values)  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    "member, expected",
    [
        (ChatMemberOwner(user=USER, is_anonymous=False), True),
        (ChatMemberMember(user=USER), True),
        (construct(ChatMemberRestricted, is_member=True), True),
        (construct(ChatMemberRestricted, is_member=False), False),
        (ChatMemberLeft(user=USER), False),
        (ChatMemberBanned(user=USER, until_date=FOREVER), False),
    ],
    ids=["owner", "member", "restricted-in", "restricted-out", "left", "banned"],
)
async def test_statuses(member: object, expected: bool) -> None:
    bot = StubBot(member)

    assert await is_member(bot=bot, cache=MockCacheBackend(), channel="@c", user_id=1) is expected  # type: ignore[arg-type]


async def test_an_administrator_is_a_member() -> None:
    bot = StubBot(construct(ChatMemberAdministrator))

    assert await is_member(bot=bot, cache=MockCacheBackend(), channel="@c", user_id=1)  # type: ignore[arg-type]

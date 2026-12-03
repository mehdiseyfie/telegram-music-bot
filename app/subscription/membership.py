"""Is this user a member of the bot's channel?

`getChatMember` on every update was the legacy bot's approach (docs/REVIEW.md #18):
slow, and fail-closed, so one Telegram hiccup locked everybody out. Here:

- answers are cached: a member for 10 minutes, a non-member for 30 seconds
  (they are about to join, and should not wait long to be let in);
- if Telegram cannot answer, the last answer seen in the past day stands,
  and with none, the user is let through (decision D2 in docs/MIGRATION_PLAN.md);
- a cache failure only costs a Telegram call.

The bot must be an administrator of the channel for `getChatMember` to work
there; until it is, every check errors and everyone is let through, which the
warning in the log makes visible.
"""

from __future__ import annotations

import logging

from aiogram import Bot
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramAPIError
from aiogram.types import ChatMemberRestricted

from app.core.cache import CacheBackend

logger = logging.getLogger(__name__)

MEMBER_TTL = 600  # seconds
NON_MEMBER_TTL = 30
LAST_KNOWN_TTL = 86_400

MEMBER_STATUSES = {
    ChatMemberStatus.CREATOR,
    ChatMemberStatus.ADMINISTRATOR,
    ChatMemberStatus.MEMBER,
}


def _key(user_id: int) -> str:
    return f"membership:{user_id}"


def _last_known_key(user_id: int) -> str:
    return f"membership:last:{user_id}"


async def is_member(
    *, bot: Bot, cache: CacheBackend, channel: str, user_id: int, fresh: bool = False
) -> bool:
    """`fresh=True` skips the cached answer (the "I've joined" button)."""
    if not fresh:
        cached = await _read(cache, _key(user_id))
        if cached is not None:
            return cached == "1"

    try:
        member = await bot.get_chat_member(chat_id=channel, user_id=user_id)
    except (TelegramAPIError, TimeoutError) as exc:
        last_known = await _read(cache, _last_known_key(user_id))
        logger.warning(
            "membership check failed (%s); using %s",
            exc,
            "the last known answer" if last_known is not None else "fail-open",
        )
        return last_known != "0"

    answer = member.status in MEMBER_STATUSES or (
        isinstance(member, ChatMemberRestricted) and member.is_member
    )
    value = "1" if answer else "0"
    await _write(cache, _key(user_id), value, MEMBER_TTL if answer else NON_MEMBER_TTL)
    await _write(cache, _last_known_key(user_id), value, LAST_KNOWN_TTL)
    return answer


async def _read(cache: CacheBackend, key: str) -> str | None:
    try:
        return await cache.get(key)
    except Exception:
        logger.warning("membership cache read failed", exc_info=True)
        return None


async def _write(cache: CacheBackend, key: str, value: str, ttl: int) -> None:
    try:
        await cache.set(key, value, expire=ttl)
    except Exception:
        logger.warning("membership cache write failed", exc_info=True)

"""Writes and business rules for the users domain.

A service takes a session and plain keyword arguments, does one thing, and
raises an `AppError` subclass when a rule is broken. It knows nothing about
Telegram, so a handler, a job or a CLI command can call it alike.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.base import UserId
from app.i18n import Language, language_from_telegram

from .exceptions import UserNotFoundError
from .models import User
from .queries import update_user_language_query, upsert_user_query


async def register_user(
    *,
    session: AsyncSession,
    telegram_id: int,
    username: str | None,
    language_code: str | None,
) -> User:
    """The user's row, created on first contact.

    `language_code` (Telegram's, e.g. "fa-IR") only decides a *new* user's
    language; an existing user keeps whatever they chose.
    """
    query = upsert_user_query(
        data=User(
            telegram_id=telegram_id,
            username=username,
            language=language_from_telegram(language_code).value,
        )
    )
    user = await session.scalar(query.returning(User))
    assert user is not None  # INSERT ... ON CONFLICT DO UPDATE always returns the row
    return user


async def change_language(*, session: AsyncSession, user_id: UserId, language: Language) -> User:
    query = update_user_language_query(user_id=user_id, language=language)
    user = await session.scalar(query.returning(User))
    if user is None:
        raise UserNotFoundError()
    return user

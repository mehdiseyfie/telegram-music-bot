"""Builders and readers for test data, so each test's arrange step stays short."""

from __future__ import annotations

from typing import Any

import sqlalchemy as sa
from aiogram.types import InlineKeyboardMarkup

from app.core.database import Database
from app.i18n import Language
from app.playlists.models import Playlist, PlaylistTrack
from app.users.models import User
from app.users.queries import upsert_user_query


async def create_user(
    database: Database,
    *,
    telegram_id: int = 1001,
    language: Language = Language.EN,
    username: str | None = "alice",
) -> User:
    async with database.begin() as session:
        user = await session.scalar(
            upsert_user_query(
                data=User(telegram_id=telegram_id, language=language.value, username=username)
            ).returning(User)
        )
    assert user is not None
    return user


async def users_with_telegram_id(database: Database, telegram_id: int) -> list[User]:
    async with database.begin() as session:
        rows = await session.scalars(sa.select(User).where(User.telegram_id == telegram_id))
        return list(rows)


def button_data(markup: Any) -> list[str | None]:
    """Every button's callback data, row by row flattened (None for URL buttons)."""
    assert isinstance(markup, InlineKeyboardMarkup)
    return [button.callback_data for row in markup.inline_keyboard for button in row]


async def playlists_of(database: Database, telegram_id: int) -> list[Playlist]:
    async with database.begin() as session:
        rows = await session.scalars(
            sa.select(Playlist)
            .join(User, User.id == Playlist.owner_id)
            .where(User.telegram_id == telegram_id)
            .order_by(Playlist.created_at)
        )
        return list(rows)


async def tracks_of(database: Database, playlist: Playlist) -> list[PlaylistTrack]:
    async with database.begin() as session:
        rows = await session.scalars(
            sa.select(PlaylistTrack)
            .where(PlaylistTrack.playlist_id == playlist.id)
            .order_by(PlaylistTrack.position)
        )
        return list(rows)

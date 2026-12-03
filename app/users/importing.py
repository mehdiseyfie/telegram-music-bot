"""Copying users from the legacy MySQL database (decision D1: users only).

The legacy `users` table had `id` (a uuid string), `telegram_id`,
`username` and `language` ('en', 'fa', or anything a bug left there). Each
user keeps their id and their language choice; anything unreadable falls
back the way a new user would. Rows whose `telegram_id` is already in
PostgreSQL are left alone, so the import can be run again safely -- for
instance once more right before the cutover.

Playlists are not imported: the legacy rows store a URL in place of the
Spotify id and have no source (docs/REVIEW.md #26), and the playlists themselves
stay on the bot's Spotify account either way.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.base import UserId
from app.i18n import DEFAULT_LANGUAGE, Language

from .models import User

USERNAME_MAX = 32
LANGUAGES = frozenset(language.value for language in Language)
BATCH_SIZE = 1000


@dataclass(frozen=True, slots=True)
class ImportResult:
    read: int
    inserted: int
    skipped: int  # unusable rows: no telegram id


def legacy_user_row(row: Mapping[str, Any]) -> dict[str, Any] | None:
    """A legacy row as values for `users`, or None when it has no usable telegram id."""
    try:
        telegram_id = int(row["telegram_id"])
    except (KeyError, TypeError, ValueError):
        return None
    if telegram_id <= 0:
        return None

    try:
        user_id = uuid.UUID(str(row.get("id")))
    except ValueError:
        user_id = uuid.uuid4()

    language = str(row.get("language") or "").strip().lower()
    username = row.get("username")
    return {
        "id": UserId(user_id),
        "telegram_id": telegram_id,
        "username": str(username)[:USERNAME_MAX] if username else None,
        "language": language if language in LANGUAGES else DEFAULT_LANGUAGE.value,
    }


async def import_users(*, session: AsyncSession, rows: Iterable[Mapping[str, Any]]) -> ImportResult:
    values: list[dict[str, Any]] = []
    read = skipped = 0
    for row in rows:
        read += 1
        converted = legacy_user_row(row)
        if converted is None:
            skipped += 1
        else:
            values.append(converted)

    inserted = 0
    for start in range(0, len(values), BATCH_SIZE):
        batch = values[start : start + BATCH_SIZE]
        # No conflict target: a clash on the telegram id (already imported, or the
        # user reached the new bot first) or on the id is skipped either way.
        result = await session.execute(
            pg_insert(User).values(batch).on_conflict_do_nothing().returning(User.id)
        )
        inserted += len(result.all())
    return ImportResult(read=read, inserted=inserted, skipped=skipped)

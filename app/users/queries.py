"""Statement builders for the users table. Nothing here touches a session."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import Insert as PgInsert
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.database.base import UserId, column_values
from app.i18n import Language

from .models import TELEGRAM_ID_IS_UNIQUE, User


def upsert_user_query(*, data: User) -> PgInsert:
    """Insert the user, or refresh the username of the row that already exists.

    One statement, so two first updates from the same user cannot race into a
    duplicate or an `IntegrityError`. `DO UPDATE` rather than `DO NOTHING`
    because only an updated row comes back from `RETURNING`. The language is
    deliberately not in the update: it is set once, on insert, and after that
    only the user changes it.
    """
    query = pg_insert(User).values(**column_values(data))
    excluded = query.excluded
    return query.on_conflict_do_update(
        constraint=TELEGRAM_ID_IS_UNIQUE,
        set_={
            "username": excluded.username,
            # Only a real change counts as an update.
            "updated_at": sa.case(
                (User.username.is_distinct_from(excluded.username), sa.func.now()),
                else_=User.updated_at,
            ),
        },
    )


def update_user_language_query(*, user_id: UserId, language: Language) -> sa.Update:
    return sa.update(User).where(User.id == user_id).values(language=language.value)

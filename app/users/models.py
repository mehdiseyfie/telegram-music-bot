"""Tables and constraints for the users domain. No queries, no rules."""

from __future__ import annotations

import uuid

from sqlalchemy import BigInteger, CheckConstraint, PrimaryKeyConstraint, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database.base import SQLBase, TimestampMixin, UserId
from app.i18n import Language

# Named here rather than inline, so the code that relies on a constraint and the
# table that declares it cannot drift apart.
TELEGRAM_ID_IS_UNIQUE = "users_telegram_id_uc"
LANGUAGE_IS_SUPPORTED = "users_language_supported"

_LANGUAGES_SQL = ", ".join(f"'{language.value}'" for language in Language)


class User(SQLBase, TimestampMixin):
    __tablename__ = "users"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="users_pk"),
        UniqueConstraint("telegram_id", name=TELEGRAM_ID_IS_UNIQUE),
        CheckConstraint(f"language IN ({_LANGUAGES_SQL})", name=LANGUAGE_IS_SUPPORTED),
    )

    telegram_id: Mapped[int] = mapped_column(BigInteger)
    language: Mapped[str] = mapped_column(String(2))
    # Telegram caps usernames at 32 characters; many users have none.
    username: Mapped[str | None] = mapped_column(String(32), default=None)
    id: Mapped[UserId] = mapped_column(default_factory=uuid.uuid4)

"""Statement builders, compiled for postgres and checked without a database."""

from __future__ import annotations

import uuid

from sqlalchemy.dialects import postgresql

from app.core.database.base import UserId
from app.i18n import Language
from app.users.models import TELEGRAM_ID_IS_UNIQUE, User
from app.users.queries import update_user_language_query, upsert_user_query


def compile_sql(query) -> str:
    return str(query.compile(dialect=postgresql.dialect()))


def test_upsert_conflicts_on_the_telegram_id_constraint() -> None:
    sql = compile_sql(upsert_user_query(data=User(telegram_id=1, language="en")))

    assert f"ON CONFLICT ON CONSTRAINT {TELEGRAM_ID_IS_UNIQUE} DO UPDATE" in sql


def test_upsert_never_overwrites_the_language() -> None:
    """An existing user's choice must survive their next first-of-the-day update."""
    sql = compile_sql(upsert_user_query(data=User(telegram_id=1, language="fa")))
    _, _, update_clause = sql.partition("DO UPDATE SET")

    assert "username" in update_clause
    assert "language" not in update_clause


def test_language_update_is_scoped_to_one_user() -> None:
    user_id = UserId(uuid.uuid4())
    query = update_user_language_query(user_id=user_id, language=Language.FA)
    sql = compile_sql(query)

    assert "WHERE users.id = " in sql
    assert query.compile().params["language"] == "fa"

"""`import_users` against a real PostgreSQL: the part of `cli import-mysql`
after the MySQL read."""

from __future__ import annotations

import uuid

from app.core.database import Database
from app.i18n import Language
from app.users.importing import import_users
from tests.helpers import create_user, users_with_telegram_id

ALICE_ID = uuid.uuid4()
LEGACY_ROWS = [
    {"id": str(ALICE_ID), "telegram_id": 100, "username": "alice", "language": "fa"},
    {"id": str(uuid.uuid4()), "telegram_id": 101, "username": None, "language": "en"},
    {"id": str(uuid.uuid4()), "telegram_id": None, "username": "broken", "language": "en"},
]


async def test_users_are_copied_with_their_ids_and_languages(database: Database) -> None:
    async with database.begin() as session:
        result = await import_users(session=session, rows=LEGACY_ROWS)

    assert (result.read, result.inserted, result.skipped) == (3, 2, 1)
    [alice] = await users_with_telegram_id(database, 100)
    assert (alice.id, alice.language, alice.username) == (ALICE_ID, "fa", "alice")


async def test_running_it_again_changes_nothing(database: Database) -> None:
    async with database.begin() as session:
        await import_users(session=session, rows=LEGACY_ROWS)
    async with database.begin() as session:
        again = await import_users(session=session, rows=LEGACY_ROWS)

    assert again.inserted == 0
    assert len(await users_with_telegram_id(database, 100)) == 1


async def test_someone_who_already_used_the_new_bot_keeps_their_row(database: Database) -> None:
    """They reached the new bot before the import: their current choice wins."""
    await create_user(database, telegram_id=100, language=Language.EN, username="alice_now")

    async with database.begin() as session:
        result = await import_users(session=session, rows=LEGACY_ROWS[:1])

    assert result.inserted == 0
    [alice] = await users_with_telegram_id(database, 100)
    assert (alice.language, alice.username) == ("en", "alice_now")

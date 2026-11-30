"""Copy users from the legacy MySQL database into PostgreSQL.

    python -m cli import-mysql --mysql-url 'mysql+pymysql://user:pass@host:3306/telegram_music_bot'

Read-only on MySQL. Safe to run more than once: users already in PostgreSQL
are skipped. See `app/users/importing.py` for what is copied and why.
"""

from __future__ import annotations

import asyncio
from typing import Any

import sqlalchemy as sa
import typer

from app.core.database import create_database
from app.users.importing import ImportResult, import_users

LEGACY_USERS = sa.text("SELECT id, telegram_id, username, language FROM users")


def _read_legacy_users(mysql_url: str) -> list[dict[str, Any]]:
    engine = sa.create_engine(mysql_url)
    try:
        with engine.connect() as connection:
            return [dict(row._mapping) for row in connection.execute(LEGACY_USERS)]
    finally:
        engine.dispose()


async def _import(mysql_url: str) -> ImportResult:
    rows = await asyncio.to_thread(_read_legacy_users, mysql_url)
    database = create_database()
    try:
        async with database.begin() as session:
            return await import_users(session=session, rows=rows)
    finally:
        await database.dispose()


def import_mysql(
    mysql_url: str = typer.Option(
        ...,
        envvar="LEGACY_MYSQL_URL",
        help="SQLAlchemy URL of the legacy database, e.g. mysql+pymysql://user:pass@host:3306/db",
    ),
) -> None:
    """Copy users (id, Telegram id, username, language) from the legacy MySQL database."""
    result = asyncio.run(_import(mysql_url))
    typer.secho(
        f"Read {result.read} legacy users: {result.inserted} imported, "
        f"{result.read - result.inserted - result.skipped} already present, "
        f"{result.skipped} unusable.",
        fg=typer.colors.GREEN,
    )

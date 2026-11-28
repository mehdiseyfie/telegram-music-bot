"""Async alembic environment.

Imports every module listed in `MODEL_MODULES` so that `--autogenerate` sees
the full metadata, then runs migrations over the app's own `DATABASE_URL`.
"""

import asyncio
import datetime as dt
import importlib
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context
from app.core.config import MODEL_MODULES, settings
from app.core.database.base import SQLBase

for module_path in MODEL_MODULES:
    try:
        importlib.import_module(module_path)
    except ImportError as exc:  # pragma: no cover - surfaces a typo in MODEL_MODULES
        raise ImportError(f"MODEL_MODULES lists '{module_path}', which cannot be imported") from exc

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# `%` is alembic's interpolation character; a URL-encoded password contains it.
config.set_main_option("sqlalchemy.url", settings.DATABASE_URL.replace("%", "%%"))

target_metadata = SQLBase.metadata


def process_revision_directives(context, revision, directives) -> None:
    """Name revisions by timestamp instead of a random hex id."""
    rev_id = dt.datetime.now(tz=dt.UTC).strftime("%Y%m%d%H%M%S")
    for directive in directives:
        directive.rev_id = rev_id


def run_migrations_offline() -> None:
    context.configure(
        url=settings.DATABASE_URL,
        target_metadata=target_metadata,
        process_revision_directives=process_revision_directives,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        process_revision_directives=process_revision_directives,
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_async_migrations())

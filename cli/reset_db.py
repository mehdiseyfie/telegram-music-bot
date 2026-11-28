import asyncio
import importlib

import typer

from app.core.config import MODEL_MODULES, Environment, settings
from app.core.database import SQLBase, create_database


async def _reset() -> None:
    for module_path in MODEL_MODULES:
        importlib.import_module(module_path)

    database = create_database()
    try:
        await database.drop_all(SQLBase.metadata)
        await database.create_all(SQLBase.metadata)
    finally:
        await database.dispose()


def reset_db() -> None:
    """Drop and recreate every table. Refuses to run outside local/test."""
    if settings.ENVIRONMENT not in (Environment.LOCAL, Environment.TEST):
        typer.secho(
            f"Refusing to reset the database in {settings.ENVIRONMENT}.", fg=typer.colors.RED
        )
        raise typer.Exit(code=1)

    if not typer.confirm(f"Drop every table in {settings.DB_NAME}?"):
        typer.echo("Operation cancelled.")
        raise typer.Exit()

    asyncio.run(_reset())
    typer.secho("Database reset.", fg=typer.colors.GREEN)

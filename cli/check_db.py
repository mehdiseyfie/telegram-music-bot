import asyncio

import typer

from app.core.database import create_database


async def _round_trip() -> None:
    database = create_database()
    try:
        await database.ping()
    finally:
        await database.dispose()


def check_db() -> None:
    """Check that the database is reachable."""
    try:
        asyncio.run(_round_trip())
    except Exception as exc:
        typer.secho(f"Database unreachable: {exc}", fg=typer.colors.RED)
        raise typer.Exit(code=1) from exc

    typer.secho("Database connected successfully", fg=typer.colors.GREEN)

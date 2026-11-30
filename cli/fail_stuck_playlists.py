import asyncio
import datetime

import typer

from app.core.database import create_database
from app.playlists.services import fail_stuck_playlists as fail_stuck_playlists_service


async def _sweep(minutes: int) -> int:
    database = create_database()
    try:
        async with database.begin() as session:
            return await fail_stuck_playlists_service(
                session=session, older_than=datetime.timedelta(minutes=minutes)
            )
    finally:
        await database.dispose()


def fail_stuck_playlists(
    minutes: int = typer.Option(15, help="Only builds in flight for longer than this."),
) -> None:
    """Fail playlist builds left in flight, so their owners can ask again.

    The bot does this for every in-flight build when it starts; this command is
    for doing it without a restart.
    """
    count = asyncio.run(_sweep(minutes))
    typer.secho(f"Failed {count} stuck playlist build(s).", fg=typer.colors.GREEN)

from pathlib import Path

import typer

from app.core.config import settings
from app.core.heartbeat import age_seconds

# Three missed beats: one late beat on a busy loop is not an outage.
MISSED_BEATS = 3


def healthcheck() -> None:
    """Exit non-zero unless the running bot has written its heartbeat recently.

    Used by the Docker HEALTHCHECK; it does not talk to Telegram or the database.
    """
    path = Path(settings.HEARTBEAT_FILE)
    age = age_seconds(path)
    limit = settings.HEARTBEAT_INTERVAL_SECONDS * MISSED_BEATS
    if age is None:
        typer.echo(f"unhealthy: no heartbeat at {path}", err=True)
        raise typer.Exit(code=1)
    if age > limit:
        typer.echo(f"unhealthy: last heartbeat {age:.0f}s ago (limit {limit}s)", err=True)
        raise typer.Exit(code=1)
    typer.echo(f"healthy: last heartbeat {age:.0f}s ago")

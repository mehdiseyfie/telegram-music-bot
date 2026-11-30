"""The project's entry point: `python -m cli <command>`.

Every operational task is a command here rather than a shell one-liner, so it
runs the same on a laptop, in CI, and in a container.
"""

import typer

from cli import (
    check_db,
    check_genres,
    fail_stuck_playlists,
    healthcheck,
    import_mysql,
    makemigrations,
    migrate,
    reset_db,
    run_bot,
    spotify_auth,
)

app = typer.Typer(help="Telegram Music Bot management commands", no_args_is_help=True)

app.command()(run_bot.run_bot)
app.command()(migrate.migrate)
app.command()(makemigrations.makemigrations)
app.command()(reset_db.reset_db)
app.command()(check_db.check_db)
app.command()(spotify_auth.spotify_auth)
app.command()(check_genres.check_genres)
app.command()(fail_stuck_playlists.fail_stuck_playlists)
app.command()(import_mysql.import_mysql)
app.command()(healthcheck.healthcheck)

if __name__ == "__main__":
    app()

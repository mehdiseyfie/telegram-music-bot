"""The project's entry point: `python -m cli <command>`.

Every operational task is a command here rather than a shell one-liner, so it
runs the same on a laptop, in CI, and in a container.
"""

import typer

from cli import check_db, makemigrations, migrate, reset_db, run_bot

app = typer.Typer(help="Telegram Music Bot management commands", no_args_is_help=True)

app.command()(run_bot.run_bot)
app.command()(migrate.migrate)
app.command()(makemigrations.makemigrations)
app.command()(reset_db.reset_db)
app.command()(check_db.check_db)

if __name__ == "__main__":
    app()

import subprocess

import typer


def makemigrations(message: str = typer.Option("", help="Migration message")) -> None:
    """Autogenerate a migration from the difference between models and database."""
    if not message:
        message = typer.prompt("Enter migration message")

    subprocess.run(["alembic", "revision", "--autogenerate", "-m", message], check=True)

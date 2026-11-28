import subprocess


def migrate() -> None:
    """Apply all pending migrations."""
    subprocess.run(["alembic", "upgrade", "head"], check=True)

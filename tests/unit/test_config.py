"""Unit tests: no database, no bot."""

from __future__ import annotations

import pytest
from pydantic import SecretStr

from app.core.config import ConfigurationError, Settings


def make_settings(**values: object) -> Settings:
    # `_env_file=None`: only what the test passes, never a .env on disk.
    return Settings(_env_file=None, **values)  # type: ignore[arg-type]


def test_database_url_is_assembled_and_url_encoded() -> None:
    settings = make_settings(
        DB_USER="bot", DB_PASSWORD="p@ss/w:rd", DB_HOST="db", DB_PORT="6543", DB_NAME="music"
    )

    assert settings.DATABASE_URL == "postgresql+asyncpg://bot:p%40ss%2Fw%3Ard@db:6543/music"


def test_explicit_database_url_wins_over_the_parts() -> None:
    url = "postgresql+asyncpg://u:p@managed.example:5432/prod"

    settings = make_settings(DATABASE_URL=url, DB_HOST="ignored")

    assert url == settings.DATABASE_URL


def test_database_parts_from_the_environment_are_used(monkeypatch: pytest.MonkeyPatch) -> None:
    """The reason the URL is built in a validator, not a class-level default."""
    monkeypatch.setenv("DB_HOST", "from-env")
    monkeypatch.delenv("DATABASE_URL", raising=False)

    assert "@from-env:" in make_settings().DATABASE_URL


def test_nothing_is_required_at_import() -> None:
    """Alembic, the CLI and the tests import settings without any secret."""
    settings = make_settings()

    assert settings.TELEGRAM_BOT_TOKEN.get_secret_value() == ""
    assert settings.SPOTIFY_REFRESH_TOKEN.get_secret_value() == ""


def test_require_names_every_missing_setting() -> None:
    settings = make_settings(SPOTIFY_CLIENT_ID="id")

    with pytest.raises(ConfigurationError, match="SPOTIFY_CLIENT_SECRET, SPOTIFY_REFRESH_TOKEN"):
        settings.require("SPOTIFY_CLIENT_ID", "SPOTIFY_CLIENT_SECRET", "SPOTIFY_REFRESH_TOKEN")


def test_require_passes_when_set() -> None:
    settings = make_settings(TELEGRAM_BOT_TOKEN=SecretStr("1:abc"))

    settings.require("TELEGRAM_BOT_TOKEN")


def test_secrets_do_not_leak_into_repr() -> None:
    settings = make_settings(TELEGRAM_BOT_TOKEN=SecretStr("1:very-secret"))

    assert "very-secret" not in repr(settings)

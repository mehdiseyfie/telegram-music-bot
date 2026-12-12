"""Application configuration.

Settings are grouped into small `BaseSettings` classes per concern and composed
into a single `Settings` object. Every value can be overridden by an environment
variable of the same name, or by an entry in `.env`.

Nothing here is required at import time. Alembic, the CLI and the test suite
import this module without a bot token or Spotify credentials; the code that
actually needs a secret checks for it where it uses it (see `require`).
"""

from __future__ import annotations

import os
from enum import StrEnum
from urllib.parse import quote_plus

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(StrEnum):
    LOCAL = "local"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


class LogFormat(StrEnum):
    CONSOLE = "console"
    JSON = "json"


class ConfigurationError(RuntimeError):
    """A setting the running code needs is missing or invalid."""


class DatabaseConfiguration(BaseSettings):
    DB_USER: str = "postgres"
    DB_PASSWORD: str = "postgres"
    DB_HOST: str = "localhost"
    DB_PORT: str = "5432"
    DB_NAME: str = "music_bot"

    # Set this to override the parts above with a ready-made URL (a managed
    # database usually hands you one). Left empty, it is assembled below.
    DATABASE_URL: str = ""

    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 10
    DB_POOL_RECYCLE: int = 300
    DB_ECHO: bool = False

    @model_validator(mode="after")
    def _assemble_database_url(self) -> DatabaseConfiguration:
        """Build DATABASE_URL from the parts, unless one was given.

        A validator rather than a default computed in the class body: a default
        is evaluated once, at import, against the *class* attributes, so setting
        DB_HOST in the environment would be silently ignored.
        """
        if not self.DATABASE_URL:
            self.DATABASE_URL = (
                f"postgresql+asyncpg://{quote_plus(self.DB_USER)}:"
                f"{quote_plus(self.DB_PASSWORD)}@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
            )
        return self


class CacheConfiguration(BaseSettings):
    CACHE_HOST: str = "localhost"
    CACHE_PORT: int = 6379
    CACHE_PASSWORD: str = ""
    CACHE_DB: int = 0
    CACHE_TIMEOUT: int = 5


class TelegramConfiguration(BaseSettings):
    TELEGRAM_BOT_TOKEN: SecretStr = SecretStr("")
    # Optional, e.g. "socks5://127.0.0.1:1080" where api.telegram.org is blocked.
    TELEGRAM_PROXY_URL: str = ""

    # Left empty, the bot asks Telegram for it at startup (`resolve_bot_username` in
    # app/bot.py). When set, it must name the bot the token belongs to.
    BOT_USERNAME: str = ""
    # Only members of this channel may use the bot: "@name", or the numeric id of a
    # private channel. Empty turns the check off. The bot must be an administrator
    # of the channel.
    CHANNEL_USERNAME: str = ""
    # Where the "join" button leads. Derived from a public "@name" channel when
    # empty; a private channel needs its invite link here.
    CHANNEL_INVITE_LINK: str = ""

    # Updates are handled as concurrent tasks; this caps how many run at once so
    # they cannot queue up behind an exhausted database pool.
    UPDATE_CONCURRENCY_LIMIT: int = 20

    @model_validator(mode="after")
    def _derive_invite_link(self) -> TelegramConfiguration:
        if not self.CHANNEL_INVITE_LINK and self.CHANNEL_USERNAME.startswith("@"):
            self.CHANNEL_INVITE_LINK = f"https://t.me/{self.CHANNEL_USERNAME.removeprefix('@')}"
        return self


class SpotifyConfiguration(BaseSettings):
    SPOTIFY_CLIENT_ID: str = ""
    SPOTIFY_CLIENT_SECRET: SecretStr = SecretStr("")
    # Only `cli spotify-auth` uses it. Must be a loopback IP: Spotify rejects "localhost".
    SPOTIFY_REDIRECT_URI: str = "http://127.0.0.1:8888/callback"
    # Refresh token of the bot's own Spotify account; print one with `cli spotify-auth`.
    SPOTIFY_REFRESH_TOKEN: SecretStr = SecretStr("")
    SPOTIFY_PROXY_URL: str = ""
    # Per request. Generous: through a VPN, a Spotify request can take 10-15 s.
    SPOTIFY_TIMEOUT_SECONDS: float = 30.0


class SimilarityConfiguration(BaseSettings):
    """Artist and track playlists: similar music from Deezer's related-artists
    graph and ReccoBeats' audio features (app/catalog/similarity)."""

    # Optional proxy for Deezer and ReccoBeats, e.g. socks5://127.0.0.1:1080
    MUSIC_DATA_PROXY_URL: str = ""
    # Gathering candidates stops after this long; the playlist is made from what
    # was found by then (fewer tracks rather than a build that never ends).
    SIMILAR_BUILD_BUDGET_SECONDS: float = 120.0
    # Spotify requests one build makes at once.
    SIMILAR_SPOTIFY_CONCURRENCY: int = 2


class LimitsConfiguration(BaseSettings):
    RATE_LIMIT_CALLS: int = 30
    # Inline queries arrive as the user types, so one search can be several updates.
    RATE_LIMIT_INLINE_CALLS: int = 60
    RATE_LIMIT_WINDOW_SECONDS: int = 60
    PLAYLIST_BUILD_CONCURRENCY: int = 4


class HealthConfiguration(BaseSettings):
    # Touched by the running bot; read by `cli healthcheck` (the Docker HEALTHCHECK).
    HEARTBEAT_FILE: str = "/tmp/telegram-music-bot.heartbeat"
    HEARTBEAT_INTERVAL_SECONDS: int = 30


class Settings(
    DatabaseConfiguration,
    CacheConfiguration,
    TelegramConfiguration,
    SpotifyConfiguration,
    SimilarityConfiguration,
    LimitsConfiguration,
    HealthConfiguration,
):
    PROJECT_NAME: str = "Telegram Music Bot"
    VERSION: str = "0.1.0"

    ENVIRONMENT: Environment = Environment.LOCAL
    DEBUG: bool = False

    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: LogFormat = LogFormat.CONSOLE

    TEST_DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:64217/music_bot_test"
    TEST_REDIS_URL: str = "redis://localhost:64218/0"

    # ENV_FILE lets a caller point at a different file entirely -- the test
    # suite sets it so a developer's real `.env` cannot leak into a test run.
    # Real environment variables still win over whatever the file says.
    model_config = SettingsConfigDict(env_file=os.environ.get("ENV_FILE", ".env"), extra="ignore")

    def require(self, *names: str) -> None:
        """Raise `ConfigurationError` unless every named setting is non-empty.

        Called where a secret is used rather than at import, so code that never
        talks to Telegram or Spotify does not need their credentials.
        """
        missing = []
        for name in names:
            value = getattr(self, name)
            if isinstance(value, SecretStr):
                value = value.get_secret_value()
            if not value:
                missing.append(name)
        if missing:
            raise ConfigurationError(f"Missing required settings: {', '.join(missing)}")


# Settings are process-wide and read once, at import. Nothing injects them as a
# dependency: a setting that can differ between two updates in the same process
# is a bug, not a feature, and pretending otherwise only adds indirection.
settings = Settings()


# `alembic/env.py` imports each of these so autogenerate can see the tables.
# A model whose module is missing here is invisible to alembic: it will never
# get a migration, and the table simply will not exist.
MODEL_MODULES: list[str] = [
    "app.users.models",
    "app.playlists.models",
]

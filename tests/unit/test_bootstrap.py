"""The pieces that wire the process together, checked without running them."""

from __future__ import annotations

import pytest
from aiogram.enums import ParseMode
from aiogram.types import User
from typer.testing import CliRunner

from app.bot import create_bot, create_dispatcher, resolve_bot_username
from app.catalog.similarity import SimilaritySources
from app.core.config import ConfigurationError, settings
from app.core.database import Database
from app.core.jobs import JobRunner
from app.exceptions import AppError
from cli.__main__ import app as cli_app
from tests.fakes import (
    FakeDeezer,
    FakeRateLimiter,
    FakeReccoBeats,
    FakeSpotify,
    MockCacheBackend,
    RecordingSession,
)


def test_cli_lists_every_command() -> None:
    result = CliRunner().invoke(cli_app, ["--help"])

    assert result.exit_code == 0
    for command in (
        "run-bot",
        "migrate",
        "makemigrations",
        "reset-db",
        "check-db",
        "spotify-auth",
        "check-genres",
        "fail-stuck-playlists",
        "import-mysql",
        "healthcheck",
    ):
        assert command in result.output


def test_bot_defaults_to_html() -> None:
    bot = create_bot(session=RecordingSession())

    assert bot.default.parse_mode == ParseMode.HTML


def test_bot_refuses_to_start_without_a_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "TELEGRAM_BOT_TOKEN", settings.TELEGRAM_BOT_TOKEN.__class__(""))

    with pytest.raises(ConfigurationError, match="TELEGRAM_BOT_TOKEN"):
        create_bot(session=RecordingSession())


def test_dispatcher_carries_its_dependencies() -> None:
    database = Database(settings.TEST_DATABASE_URL)  # creating an engine does not connect
    cache = MockCacheBackend()
    spotify = FakeSpotify()
    jobs = JobRunner(concurrency=1)
    similarity = SimilaritySources(deezer=FakeDeezer(), reccobeats=FakeReccoBeats(), cache=cache)

    dispatcher = create_dispatcher(
        database=database,
        cache=cache,
        spotify=spotify,
        similarity=similarity,
        jobs=jobs,
        rate_limiter=FakeRateLimiter(),
        channel="@channel",
    )

    assert dispatcher["database"] is database
    assert dispatcher["cache"] is cache
    assert dispatcher["spotify"] is spotify
    assert dispatcher["similarity"] is similarity
    assert dispatcher["jobs"] is jobs
    assert dispatcher["channel"] == "@channel"


def test_app_error_carries_a_key_and_params() -> None:
    class InFlight(AppError):
        key = "playlists.in_flight"

    assert InFlight().key == "playlists.in_flight"
    assert AppError("errors.rate_limited", retry_in=30).params == {"retry_in": 30}
    assert AppError().key == "errors.generic"


class _TelegramSays:
    """A bot whose `getMe` names `username`; nothing else is called."""

    def __init__(self, username: str | None) -> None:
        self.username = username

    async def get_me(self) -> User:
        return User(id=42, is_bot=True, first_name="Bot", username=self.username)


async def test_bot_username_comes_from_telegram_when_unset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "BOT_USERNAME", "")

    assert await resolve_bot_username(_TelegramSays("real_bot")) == "real_bot"  # type: ignore[arg-type]


async def test_a_configured_bot_username_may_differ_in_case_and_at_sign(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "BOT_USERNAME", "@Real_Bot")

    assert await resolve_bot_username(_TelegramSays("real_bot")) == "real_bot"  # type: ignore[arg-type]


async def test_a_bot_username_for_another_bot_stops_the_start(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "BOT_USERNAME", "someone_elses_bot")

    with pytest.raises(ConfigurationError, match="token belongs to @real_bot"):
        await resolve_bot_username(_TelegramSays("real_bot"))  # type: ignore[arg-type]

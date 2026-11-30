"""The pieces that wire the process together, checked without running them."""

from __future__ import annotations

import pytest
from aiogram.enums import ParseMode
from typer.testing import CliRunner

from app.bot import create_bot, create_dispatcher
from app.core.config import ConfigurationError, settings
from app.core.database import Database
from app.core.jobs import JobRunner
from app.exceptions import AppError
from cli.__main__ import app as cli_app
from tests.fakes import FakeRateLimiter, FakeSpotify, MockCacheBackend, RecordingSession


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

    dispatcher = create_dispatcher(
        database=database,
        cache=cache,
        spotify=spotify,
        jobs=jobs,
        rate_limiter=FakeRateLimiter(),
        channel="@channel",
    )

    assert dispatcher["database"] is database
    assert dispatcher["cache"] is cache
    assert dispatcher["spotify"] is spotify
    assert dispatcher["jobs"] is jobs
    assert dispatcher["channel"] == "@channel"


def test_app_error_carries_a_key_and_params() -> None:
    class InFlight(AppError):
        key = "playlists.in_flight"

    assert InFlight().key == "playlists.in_flight"
    assert AppError("errors.rate_limited", retry_in=30).params == {"retry_in": 30}
    assert AppError().key == "errors.generic"

from __future__ import annotations

import os
import time
import uuid
from pathlib import Path

import pytest
from typer.testing import CliRunner

from app.core.config import settings
from app.core.heartbeat import age_seconds, touch
from app.users.importing import legacy_user_row
from cli.__main__ import app as cli_app

# --- heartbeat and healthcheck -------------------------------------------------------


@pytest.fixture
def heartbeat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "beat"
    monkeypatch.setattr(settings, "HEARTBEAT_FILE", str(path))
    monkeypatch.setattr(settings, "HEARTBEAT_INTERVAL_SECONDS", 30)
    return path


def test_a_fresh_heartbeat_is_healthy(heartbeat: Path) -> None:
    touch(heartbeat)

    result = CliRunner().invoke(cli_app, ["healthcheck"])

    assert result.exit_code == 0
    assert age_seconds(heartbeat) is not None


def test_no_heartbeat_is_unhealthy(heartbeat: Path) -> None:
    assert CliRunner().invoke(cli_app, ["healthcheck"]).exit_code == 1


def test_a_stale_heartbeat_is_unhealthy(heartbeat: Path) -> None:
    touch(heartbeat)
    long_ago = time.time() - 91  # three missed 30 s beats
    os.utime(heartbeat, (long_ago, long_ago))

    assert CliRunner().invoke(cli_app, ["healthcheck"]).exit_code == 1


# --- legacy user rows ------------------------------------------------------------------


def test_a_legacy_user_keeps_their_id_and_language() -> None:
    user_id = uuid.uuid4()

    row = legacy_user_row({
        "id": str(user_id),
        "telegram_id": 42,
        "username": "sara",
        "language": "fa",
    })

    assert row == {"id": user_id, "telegram_id": 42, "username": "sara", "language": "fa"}


@pytest.mark.parametrize("language", [None, "", "de", "persian"])
def test_an_unreadable_language_becomes_the_default(language: str | None) -> None:
    row = legacy_user_row({"id": str(uuid.uuid4()), "telegram_id": 1, "language": language})

    assert row is not None and row["language"] == "en"


def test_a_broken_id_gets_a_new_one_and_long_usernames_are_cut() -> None:
    row = legacy_user_row({"id": "not-a-uuid", "telegram_id": "7", "username": "x" * 50})

    assert row is not None
    assert isinstance(row["id"], uuid.UUID)
    assert (row["telegram_id"], len(row["username"])) == (7, 32)


@pytest.mark.parametrize("telegram_id", [None, "abc", 0, -5])
def test_rows_without_a_usable_telegram_id_are_skipped(telegram_id: object) -> None:
    assert legacy_user_row({"id": str(uuid.uuid4()), "telegram_id": telegram_id}) is None

from __future__ import annotations

import datetime
import uuid

import pytest
from sqlalchemy.dialects import postgresql

from app.catalog.exceptions import UnknownChoiceError
from app.catalog.sources import SourceType, validate_source
from app.core.database.base import PlaylistId, UserId
from app.i18n import Language, t
from app.playlists.callbacks import ChooseSizeCB
from app.playlists.jobs import spotify_name
from app.playlists.models import IN_FLIGHT, Playlist, PlaylistStatus
from app.playlists.queries import fail_stuck_query, request_playlist_query, transition_query
from app.playlists.views import FAILURE_MESSAGES, failed_view, ready_view
from tests.helpers import button_data


def compile_sql(query) -> str:
    return " ".join(str(query.compile(dialect=postgresql.dialect())).split())


def a_playlist(**values: object) -> Playlist:
    defaults: dict[str, object] = {
        "owner_id": UserId(uuid.uuid4()),
        "source_type": "genre",
        "source_value": "rock",
        "requested_count": 50,
    }
    return Playlist(**{**defaults, **values})  # type: ignore[arg-type]


# --- queries ------------------------------------------------------------------


def test_a_request_yields_to_a_build_already_in_flight() -> None:
    sql = compile_sql(request_playlist_query(data=a_playlist()))

    assert "ON CONFLICT (owner_id) WHERE status IN ('pending', 'building') DO NOTHING" in sql


def test_a_transition_only_moves_a_playlist_from_its_expected_state() -> None:
    query = transition_query(
        playlist_id=PlaylistId(uuid.uuid4()),
        from_statuses=[PlaylistStatus.PENDING],
        to_status=PlaylistStatus.BUILDING,
    )
    sql = compile_sql(query)

    assert "WHERE playlists.id = " in sql
    assert "AND playlists.status IN (" in sql


def test_the_stuck_sweep_only_touches_old_in_flight_builds() -> None:
    sql = compile_sql(
        fail_stuck_query(updated_before=datetime.datetime.now(datetime.UTC), error_code="x")
    )

    assert "playlists.status IN (" in sql
    assert "playlists.updated_at < " in sql
    assert len(IN_FLIGHT) == 2


# --- source validation ----------------------------------------------------------


@pytest.mark.parametrize(
    "source, value",
    [
        (SourceType.GENRE, "rock"),
        (SourceType.MOOD, "happy"),
        (SourceType.ARTIST, "4Z8W4fKeB5YxbusRsdQVPb"),
        (SourceType.TRACK, "7ouMYWpwJ422jRcDASZB7P"),
    ],
)
def test_offered_sources_are_valid(source: SourceType, value: str) -> None:
    validate_source(source, value)


@pytest.mark.parametrize(
    "source, value",
    [
        (SourceType.GENRE, "reggaeton"),  # pruned in Phase 3
        (SourceType.MOOD, "grumpy"),
        (SourceType.ARTIST, "4Z8W4fKeB5YxbusRsdQVP"),  # 21 characters
        (SourceType.TRACK, "7ouMYWpwJ422jRcDASZB7-"),
    ],
)
def test_other_sources_are_unknown_choices(source: SourceType, value: str) -> None:
    with pytest.raises(UnknownChoiceError):
        validate_source(source, value)


# --- views ----------------------------------------------------------------------


def test_the_spotify_name_carries_the_count_and_fits() -> None:
    assert spotify_name("Rock Genre Playlist", 50) == "Rock Genre Playlist (50 tracks)"
    long_name = spotify_name("x" * 200, 100)
    assert len(long_name) == 100 and long_name.endswith(" (100 tracks)")


def test_a_title_from_spotify_is_escaped() -> None:
    playlist = a_playlist(title="Inspired by <3 & Me", spotify_id="p1", track_count=50)

    text, _ = ready_view(Language.EN, playlist)

    assert "Inspired by &lt;3 &amp; Me" in text
    assert "<3" not in text


def test_a_full_playlist_does_not_mention_missing_tracks() -> None:
    playlist = a_playlist(title="T", spotify_id="p1", track_count=50)

    text, keyboard = ready_view(Language.FA, playlist)

    assert text == t("playlists.ready", Language.FA, title="T")
    assert ChooseSizeCB(source=SourceType.GENRE, value="rock").pack() in button_data(keyboard)


@pytest.mark.parametrize("error_code", [*FAILURE_MESSAGES, "something-new"])
def test_every_failure_has_a_message(error_code: str) -> None:
    text, _ = failed_view(Language.FA, error_code)

    assert text

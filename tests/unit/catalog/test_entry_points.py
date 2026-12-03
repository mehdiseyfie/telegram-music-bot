"""Deep links, inline query parsing and the browsing views, without a database."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse

import pytest

from app.catalog.callbacks import GenrePageCB
from app.catalog.deeplinks import decode_payload, encode_payload, start_link
from app.catalog.genres import GENRES
from app.catalog.inline import SWITCH_TEXT, InlineKind, parse_inline_query
from app.catalog.moods import Mood
from app.catalog.sources import SourceType
from app.catalog.views import (
    GENRES_PER_PAGE,
    artist_result,
    genre_page_count,
    genre_results,
    genres_view,
    moods_view,
    search_prompt_view,
    track_result,
)
from app.core.config import settings
from app.i18n import Language, t
from app.playlists.callbacks import ChooseSizeCB
from tests.fakes.spotify import make_artist, make_track
from tests.helpers import button_data

SPOTIFY_ID = "4Z8W4fKeB5YxbusRsdQVPb"
TELEGRAM_PAYLOAD = re.compile(r"[A-Za-z0-9_-]{1,64}")


# --- deep links ------------------------------------------------------------------


@pytest.mark.parametrize(
    "source, value",
    [
        (SourceType.TRACK, SPOTIFY_ID),
        (SourceType.ARTIST, SPOTIFY_ID),
        (SourceType.GENRE, max(GENRES, key=len)),
        (SourceType.MOOD, Mood.ENERGETIC.value),
    ],
)
def test_payloads_round_trip_and_fit_telegrams_rules(source: SourceType, value: str) -> None:
    payload = encode_payload(source, value)

    assert TELEGRAM_PAYLOAD.fullmatch(payload)
    assert decode_payload(payload) == (source, value)


@pytest.mark.parametrize("payload", ["", "x", "t_", "_abc", "z_abc", "track_abc"])
def test_payloads_this_bot_did_not_write_decode_to_nothing(payload: str) -> None:
    assert decode_payload(payload) is None


def test_the_start_link_opens_the_bots_private_chat() -> None:
    url = urlparse(start_link(SourceType.TRACK, SPOTIFY_ID))

    assert (url.netloc, url.path) == ("t.me", f"/{settings.BOT_USERNAME}")
    assert parse_qs(url.query) == {"start": [f"t_{SPOTIFY_ID}"]}


# --- inline query parsing -------------------------------------------------------------


@pytest.mark.parametrize(
    "query, expected",
    [
        ("shape of you", (InlineKind.SONG, "shape of you")),
        ("  shape   of you ", (InlineKind.SONG, "shape of you")),
        ("song: Shape of You", (InlineKind.SONG, "Shape of You")),
        ("son:Shape", (InlineKind.SONG, "Shape")),  # the legacy bot's prefix
        ("trk: Shape", (InlineKind.SONG, "Shape")),  # what its instructions said
        ("artist: Adele", (InlineKind.ARTIST, "Adele")),
        ("Artist:Adele", (InlineKind.ARTIST, "Adele")),
        ("art: Adele", (InlineKind.ARTIST, "Adele")),
        ("genre: hip", (InlineKind.GENRE, "hip")),
        ("genre:", (InlineKind.GENRE, "")),
        ("", (InlineKind.SONG, "")),
    ],
)
def test_inline_queries_are_parsed(query: str, expected: tuple[InlineKind, str]) -> None:
    assert parse_inline_query(query) == expected


@pytest.mark.parametrize("kind", list(InlineKind))
def test_every_search_button_is_understood_by_the_parser(kind: InlineKind) -> None:
    """The legacy bot's button and handler disagreed on the prefix (docs/REVIEW.md #16)."""
    assert parse_inline_query(SWITCH_TEXT[kind] + "abba")[0] is kind


# --- browsing views ----------------------------------------------------------------------


@pytest.mark.parametrize("kind", [InlineKind.SONG, InlineKind.ARTIST])
def test_search_prompts_open_inline_mode_with_the_right_prefix(kind: InlineKind) -> None:
    text, keyboard = search_prompt_view(Language.EN, kind)

    assert f"@{settings.BOT_USERNAME}" in text
    assert keyboard.inline_keyboard[0][0].switch_inline_query_current_chat == SWITCH_TEXT[kind]


def test_the_mood_screen_offers_every_mood() -> None:
    _, keyboard = moods_view(Language.FA)

    assert button_data(keyboard)[: len(Mood)] == [
        ChooseSizeCB(source=SourceType.MOOD, value=mood.value).pack() for mood in Mood
    ]
    assert keyboard.inline_keyboard[0][0].text == t("catalog.mood.happy", Language.FA)


def test_genre_pages_cover_every_genre_exactly_once() -> None:
    seen: list[str] = []
    for page in range(genre_page_count()):
        _, keyboard = genres_view(Language.EN, page)
        seen += [
            ChooseSizeCB.unpack(data).value
            for data in button_data(keyboard)
            if data and data.startswith("ps:")
        ]

    assert seen == list(GENRES)


def test_genre_navigation_only_offers_pages_that_exist() -> None:
    first = button_data(genres_view(Language.EN, 0)[1])
    last = button_data(genres_view(Language.EN, genre_page_count() - 1)[1])

    assert GenrePageCB(page=1).pack() in first
    assert not any(data and data.startswith("gp:") and data != "gp:1" for data in first)
    assert GenrePageCB(page=genre_page_count() - 2).pack() in last
    assert GenrePageCB(page=genre_page_count()).pack() not in last


def test_an_out_of_range_page_shows_the_last_one() -> None:
    text, keyboard = genres_view(Language.EN, 99)

    assert text == genres_view(Language.EN, genre_page_count() - 1)[0]
    assert len([d for d in button_data(keyboard) if d and d.startswith("ps:")]) <= GENRES_PER_PAGE


# --- inline results -------------------------------------------------------------------------


def test_a_track_result_escapes_spotify_text_and_links_into_the_bot() -> None:
    track = make_track(SPOTIFY_ID, name="<3 & You", artist="A&B")

    result = track_result(Language.EN, track)

    assert result.id == f"t:{SPOTIFY_ID}"
    assert result.title == "<3 & You"  # plain text field, shown as is
    text = result.input_message_content.message_text  # type: ignore[union-attr]
    assert "<b>&lt;3 &amp; You</b> — A&amp;B" in text
    [[button]] = result.reply_markup.inline_keyboard  # type: ignore[union-attr]
    assert button.url == start_link(SourceType.TRACK, SPOTIFY_ID)


def test_an_artist_result_needs_no_followers_or_genres() -> None:
    result = artist_result(Language.FA, make_artist(SPOTIFY_ID, name="Ebi"))

    assert result.id == f"a:{SPOTIFY_ID}"
    assert result.description == t("catalog.inline_artist_description", Language.FA)


def test_genre_results_match_slugs_by_words() -> None:
    assert [r.id for r in genre_results(Language.EN, "hip hop")] == ["g:hip-hop"]
    assert len(genre_results(Language.EN, "")) == min(50, len(GENRES))
    assert genre_results(Language.EN, "nothing-like-this") == []

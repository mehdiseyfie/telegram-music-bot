"""Browsing to a playlist: menu sections, deep links and inline mode, through
the real dispatcher, database and job runner, with FakeSpotify."""

from __future__ import annotations

import asyncio
import logging

import pytest
from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import AnswerInlineQuery, EditMessageText, SendMessage

from app.catalog import handlers as catalog_handlers
from app.catalog.callbacks import GenrePageCB
from app.catalog.deeplinks import start_link
from app.catalog.inline import SWITCH_TEXT, InlineKind
from app.catalog.moods import MOOD_QUERIES, Mood
from app.catalog.sources import SourceType
from app.core.database import Database
from app.core.jobs import JobRunner
from app.i18n import Language, t
from app.integrations.spotify import SpotifyRateLimited, SpotifyUnavailable
from app.menu.callbacks import MenuAction, MenuCB
from app.playlists.callbacks import BuildCB, ChooseSizeCB
from tests.fakes import (
    FakeSpotify,
    RecordingSession,
    callback_update,
    inline_update,
    make_user,
    message_update,
)
from tests.fakes.spotify import ids, make_artist, track_page
from tests.helpers import button_data, playlists_of, users_with_telegram_id

USER = make_user(user_id=50)
SPOTIFY_ID = "7ouMYWpwJ422jRcDASZB7P"


async def press(dispatcher: Dispatcher, bot: Bot, data: str, *, update_id: int = 1) -> None:
    await dispatcher.feed_update(bot, callback_update(data, user=USER, update_id=update_id))


# --- menu sections -------------------------------------------------------------------


async def test_songs_and_artists_open_inline_search(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession
) -> None:
    await press(dispatcher, bot, MenuCB(action=MenuAction.SONGS).pack(), update_id=1)
    await press(dispatcher, bot, MenuCB(action=MenuAction.ARTISTS).pack(), update_id=2)

    songs, artists = telegram.sent(EditMessageText)
    for screen, kind in ((songs, InlineKind.SONG), (artists, InlineKind.ARTIST)):
        search_button = screen.reply_markup.inline_keyboard[0][0]
        assert search_button.switch_inline_query_current_chat == SWITCH_TEXT[kind]
    assert songs.text.startswith("🎵") and artists.text.startswith("🎤")


async def test_genres_page_through_the_list(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession
) -> None:
    await press(dispatcher, bot, MenuCB(action=MenuAction.GENRES).pack(), update_id=1)
    await press(dispatcher, bot, GenrePageCB(page=1).pack(), update_id=2)

    first, second = telegram.sent(EditMessageText)
    assert "1" in first.text and "2" in second.text
    assert set(button_data(first.reply_markup)).isdisjoint(
        d for d in button_data(second.reply_markup) if d and d.startswith("ps:")
    )


async def test_a_mood_from_the_menu_ends_in_a_ready_playlist(
    dispatcher: Dispatcher,
    bot: Bot,
    telegram: RecordingSession,
    database: Database,
    jobs: JobRunner,
    spotify: FakeSpotify,
) -> None:
    """The whole path a user taps through: menu -> mood -> size -> playlist."""
    for query in MOOD_QUERIES[Mood.CALM]:
        spotify.track_pages[query] = [track_page(ids(query[:4]), has_next=False)]

    await press(dispatcher, bot, MenuCB(action=MenuAction.MOODS).pack(), update_id=1)
    moods = telegram.sent(EditMessageText)[-1]
    calm = ChooseSizeCB(source=SourceType.MOOD, value="calm").pack()
    assert calm in button_data(moods.reply_markup)

    await press(dispatcher, bot, calm, update_id=2)
    sizes = telegram.sent(EditMessageText)[-1]
    build_50 = BuildCB(source=SourceType.MOOD, value="calm", count=50).pack()
    assert build_50 in button_data(sizes.reply_markup)

    await press(dispatcher, bot, build_50, update_id=3)
    await jobs.wait_idle()

    [playlist] = await playlists_of(database, 50)
    assert (playlist.status, playlist.title) == ("ready", "Calm Mood Playlist")
    assert t("playlists.ready", Language.EN, title="Calm Mood Playlist") in (
        telegram.sent(EditMessageText)[-1].text
    )


# --- deep links from inline results ------------------------------------------------------


async def test_a_deep_link_goes_straight_to_the_size_picker(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession
) -> None:
    await dispatcher.feed_update(bot, message_update(f"/start t_{SPOTIFY_ID}", user=USER))

    [reply] = telegram.sent(SendMessage)
    assert reply.text == t("playlists.choose_size", Language.EN)
    assert BuildCB(source=SourceType.TRACK, value=SPOTIFY_ID, count=100).pack() in button_data(
        reply.reply_markup
    )


async def test_a_deep_link_registers_a_brand_new_user(
    dispatcher: Dispatcher, bot: Bot, database: Database
) -> None:
    newcomer = make_user(user_id=51, language_code="fa")

    await dispatcher.feed_update(bot, message_update("/start g_rock", user=newcomer))

    [row] = await users_with_telegram_id(database, 51)
    assert row.language == "fa"


async def test_a_bad_or_stale_deep_link_shows_the_menu(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession
) -> None:
    for update_id, payload in enumerate(["g_reggaeton", "t_short", "x_y", "nonsense"], start=1):
        await dispatcher.feed_update(
            bot, message_update(f"/start {payload}", user=USER, update_id=update_id)
        )

    assert [m.text for m in telegram.sent(SendMessage)] == [t("menu.title", Language.EN)] * 4


# --- inline mode -----------------------------------------------------------------------------


async def test_inline_song_search_links_each_result_into_the_bot(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession, spotify: FakeSpotify
) -> None:
    spotify.track_pages["shape of you"] = [track_page([SPOTIFY_ID])]

    await dispatcher.feed_update(bot, inline_update("shape of you", user=USER))

    [answer] = telegram.sent(AnswerInlineQuery)
    assert answer.is_personal is True
    [result] = answer.results
    assert result.id == f"t:{SPOTIFY_ID}"
    assert result.reply_markup.inline_keyboard[0][0].url == start_link(SourceType.TRACK, SPOTIFY_ID)


async def test_inline_artist_search(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession, spotify: FakeSpotify
) -> None:
    spotify.artist_results["Ebi"] = [make_artist("0SJ9xWlIIoAlqqzr6jVbGA", name="Ebi")]

    await dispatcher.feed_update(bot, inline_update("artist: Ebi", user=USER))

    [answer] = telegram.sent(AnswerInlineQuery)
    assert [r.title for r in answer.results] == ["Ebi"]


async def test_inline_genre_search_needs_no_spotify(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession, spotify: FakeSpotify
) -> None:
    await dispatcher.feed_update(bot, inline_update("genre: iran", user=USER))

    [answer] = telegram.sent(AnswerInlineQuery)
    assert [r.id for r in answer.results] == ["g:iranian"]
    assert spotify.calls == []


async def test_a_too_short_query_asks_nobody(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession, spotify: FakeSpotify
) -> None:
    await dispatcher.feed_update(bot, inline_update("a", user=USER))

    [answer] = telegram.sent(AnswerInlineQuery)
    assert answer.results == []
    assert spotify.calls == []


async def test_a_spotify_outage_still_answers_the_inline_query(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession, spotify: FakeSpotify
) -> None:
    spotify.failures["search_tracks"] = SpotifyUnavailable("down", status=503)

    await dispatcher.feed_update(bot, inline_update("shape of you", user=USER))

    [answer] = telegram.sent(AnswerInlineQuery)
    assert answer.results == []
    assert answer.cache_time == 5  # not cached for long: Spotify may be back soon


async def test_a_slow_spotify_is_given_up_on_before_telegram_drops_the_query(
    dispatcher: Dispatcher,
    bot: Bot,
    telegram: RecordingSession,
    spotify: FakeSpotify,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(catalog_handlers, "INLINE_SEARCH_SECONDS", 0.05)
    spotify.gate = asyncio.Event()  # every search hangs

    await dispatcher.feed_update(bot, inline_update("shape of you", user=USER))

    [answer] = telegram.sent(AnswerInlineQuery)
    assert answer.results == []
    assert answer.cache_time == 0  # the next keystroke asks Spotify again


async def test_a_rate_limited_spotify_gets_an_empty_answer_not_an_error(
    dispatcher: Dispatcher,
    bot: Bot,
    telegram: RecordingSession,
    spotify: FakeSpotify,
    caplog: pytest.LogCaptureFixture,
) -> None:
    spotify.failures["search_tracks"] = SpotifyRateLimited(75257)

    with caplog.at_level(logging.WARNING):
        await dispatcher.feed_update(bot, inline_update("shape of you", user=USER))

    [answer] = telegram.sent(AnswerInlineQuery)
    assert (answer.results, answer.cache_time) == ([], 5)
    assert not any(record.exc_info for record in caplog.records)  # no traceback


async def test_an_expired_inline_query_is_dropped_quietly(
    dispatcher: Dispatcher,
    bot: Bot,
    telegram: RecordingSession,
    spotify: FakeSpotify,
    caplog: pytest.LogCaptureFixture,
) -> None:
    spotify.track_pages["shape of you"] = [track_page([SPOTIFY_ID])]

    def too_old(bot: Bot, method: AnswerInlineQuery) -> None:
        raise TelegramBadRequest(
            method=method,
            message="Bad Request: query is too old and response timeout expired or query ID is invalid",
        )

    telegram.respond(AnswerInlineQuery, too_old)

    await dispatcher.feed_update(bot, inline_update("shape of you", user=USER))

    assert len(telegram.sent(AnswerInlineQuery)) == 1  # no second, doomed answer from on_error
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]

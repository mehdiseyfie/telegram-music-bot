"""Asking for a playlist and building it: real dispatcher, real database, real
job runner, FakeSpotify. Each test waits for the job with `jobs.wait_idle()`."""

from __future__ import annotations

import asyncio
import datetime
import logging

import pytest
import sqlalchemy as sa
from aiogram import Bot, Dispatcher
from aiogram.methods import AnswerCallbackQuery, EditMessageText

from app.catalog.similarity import SimilaritySources
from app.catalog.sources import SourceType
from app.core.database import Database
from app.core.database.base import column_values
from app.core.jobs import JobRunner
from app.i18n import Language, t
from app.integrations.spotify import Page, SpotifyRateLimited, Track
from app.playlists.callbacks import BuildCB, ChooseSizeCB
from app.playlists.jobs import BuildRequest, build_playlist
from app.playlists.models import Playlist, PlaylistStatus
from app.playlists.services import fail_stuck_playlists
from tests.fakes import (
    FakeDeezer,
    FakeReccoBeats,
    FakeSpotify,
    RecordingSession,
    callback_update,
    make_user,
)
from tests.fakes.reccobeats import sound
from tests.fakes.spotify import ids, make_artist, make_track, track_page
from tests.helpers import button_data, create_user, playlists_of, tracks_of

USER = make_user(user_id=40)
ROCK_50 = BuildCB(source=SourceType.GENRE, value="rock", count=50).pack()


@pytest.fixture
def rock(spotify: FakeSpotify) -> FakeSpotify:
    """Twelve rock tracks: ten on the first page, two on the last."""
    spotify.track_pages['genre:"rock"'] = [
        track_page(ids("a")),
        track_page(["b1", "b2"], has_next=False),
    ]
    return spotify


def a_pending_playlist(**values: object) -> Playlist:
    """A row as `request_playlist` would write it (ids come from the dataclass default)."""
    defaults: dict[str, object] = {
        "source_type": "genre",
        "source_value": "rock",
        "requested_count": 50,
    }
    return Playlist(**{**defaults, **values})  # type: ignore[arg-type]


async def press(dispatcher: Dispatcher, bot: Bot, data: str, *, update_id: int = 1) -> None:
    await dispatcher.feed_update(bot, callback_update(data, user=USER, update_id=update_id))


async def test_choosing_a_source_asks_for_the_size(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession
) -> None:
    await press(dispatcher, bot, ChooseSizeCB(source=SourceType.GENRE, value="rock").pack())

    [edit] = telegram.sent(EditMessageText)
    assert edit.text == t("playlists.choose_size", Language.EN)
    assert button_data(edit.reply_markup)[:2] == [
        BuildCB(source=SourceType.GENRE, value="rock", count=50).pack(),
        BuildCB(source=SourceType.GENRE, value="rock", count=100).pack(),
    ]


async def test_a_playlist_is_built_saved_and_shown(
    dispatcher: Dispatcher,
    bot: Bot,
    telegram: RecordingSession,
    database: Database,
    jobs: JobRunner,
    rock: FakeSpotify,
) -> None:
    await press(dispatcher, bot, ROCK_50)
    await jobs.wait_idle()

    [playlist] = await playlists_of(database, 40)
    assert (playlist.status, playlist.spotify_id, playlist.track_count) == ("ready", "pl1", 12)
    assert playlist.title == "Rock Genre Playlist"
    tracks = await tracks_of(database, playlist)
    assert [track.spotify_track_id for track in tracks] == [*ids("a"), "b1", "b2"]
    assert [track.position for track in tracks] == list(range(12))

    created = rock.playlists["pl1"]
    assert created["name"] == "Rock Genre Playlist (12 tracks)"
    assert len(created["uris"]) == 12

    building, ready = telegram.sent(EditMessageText)
    assert building.text == t("playlists.building", Language.EN)
    assert ready.message_id == building.message_id  # the same message, replaced
    assert t("playlists.fewer_tracks", Language.EN, found=12, requested=50) in ready.text
    [open_button] = ready.reply_markup.inline_keyboard[0]
    assert open_button.url == "https://open.spotify.com/playlist/pl1"
    assert ChooseSizeCB(source=SourceType.GENRE, value="rock").pack() in button_data(
        ready.reply_markup
    )


async def test_a_second_tap_while_building_is_refused(
    dispatcher: Dispatcher,
    bot: Bot,
    telegram: RecordingSession,
    database: Database,
    jobs: JobRunner,
    rock: FakeSpotify,
) -> None:
    """The legacy bot built one playlist per tap; the database now allows one in flight."""
    rock.gate = asyncio.Event()  # hold the first build mid-search

    await press(dispatcher, bot, ROCK_50, update_id=1)
    await press(dispatcher, bot, ROCK_50, update_id=2)

    answers = telegram.sent(AnswerCallbackQuery)
    assert answers[-1].text == t("playlists.in_flight", Language.EN)
    assert answers[-1].show_alert is True

    rock.gate.set()
    await jobs.wait_idle()
    assert [p.status for p in await playlists_of(database, 40)] == ["ready"]
    assert len(rock.playlists) == 1


async def test_another_playlist_can_be_asked_for_once_the_first_is_done(
    dispatcher: Dispatcher, bot: Bot, database: Database, jobs: JobRunner, rock: FakeSpotify
) -> None:
    await press(dispatcher, bot, ROCK_50, update_id=1)
    await jobs.wait_idle()
    await press(dispatcher, bot, ROCK_50, update_id=2)
    await jobs.wait_idle()

    assert [p.status for p in await playlists_of(database, 40)] == ["ready", "ready"]


async def test_nothing_is_created_on_spotify_when_no_tracks_are_found(
    dispatcher: Dispatcher,
    bot: Bot,
    telegram: RecordingSession,
    database: Database,
    jobs: JobRunner,
    spotify: FakeSpotify,
) -> None:
    await press(dispatcher, bot, ROCK_50)
    await jobs.wait_idle()

    [playlist] = await playlists_of(database, 40)
    assert (playlist.status, playlist.error_code) == ("failed", "no_tracks")
    assert spotify.playlists == {}
    assert telegram.sent(EditMessageText)[-1].text == t("playlists.no_tracks", Language.EN)


async def test_a_rate_limited_build_says_to_try_again_shortly(
    dispatcher: Dispatcher,
    bot: Bot,
    telegram: RecordingSession,
    database: Database,
    jobs: JobRunner,
    rock: FakeSpotify,
) -> None:
    rock.failures["search_tracks"] = SpotifyRateLimited(retry_after=60)

    await press(dispatcher, bot, ROCK_50)
    await jobs.wait_idle()

    [playlist] = await playlists_of(database, 40)
    assert (playlist.status, playlist.error_code) == ("failed", "rate_limited")
    assert telegram.sent(EditMessageText)[-1].text == t("playlists.rate_limited", Language.EN)


async def test_a_failure_after_creating_on_spotify_leaves_a_trail(
    dispatcher: Dispatcher,
    bot: Bot,
    telegram: RecordingSession,
    database: Database,
    jobs: JobRunner,
    rock: FakeSpotify,
    caplog: pytest.LogCaptureFixture,
) -> None:
    rock.failures["add_playlist_items"] = RuntimeError("boom")

    with caplog.at_level(logging.ERROR, logger="app.playlists.jobs"):
        await press(dispatcher, bot, ROCK_50)
        await jobs.wait_idle()

    [playlist] = await playlists_of(database, 40)
    assert (playlist.status, playlist.error_code, playlist.spotify_id) == ("failed", "error", None)
    assert await tracks_of(database, playlist) == []
    assert any("pl1" in record.getMessage() for record in caplog.records)  # the orphan's id
    assert telegram.sent(EditMessageText)[-1].text == t("playlists.failed", Language.EN)


async def test_an_artist_playlist_is_named_after_the_artist(
    dispatcher: Dispatcher, bot: Bot, database: Database, jobs: JobRunner, spotify: FakeSpotify
) -> None:
    artist_id = "4Z8W4fKeB5YxbusRsdQVPb"
    spotify.add_artists(make_artist(artist_id, name="Radiohead"))
    # Credited to this Radiohead: tracks by namesakes are left out.
    spotify.track_pages['artist:"Radiohead"'] = [
        Page[Track](items=[make_track(i, artist_id=artist_id) for i in ids("r", 5)])
    ]

    await press(
        dispatcher, bot, BuildCB(source=SourceType.ARTIST, value=artist_id, count=50).pack()
    )
    await jobs.wait_idle()

    [playlist] = await playlists_of(database, 40)
    assert (playlist.status, playlist.title) == ("ready", "Inspired by Radiohead")


async def test_a_track_playlist_holds_similar_music_and_says_when_it_is_short(
    dispatcher: Dispatcher,
    bot: Bot,
    telegram: RecordingSession,
    database: Database,
    jobs: JobRunner,
    spotify: FakeSpotify,
    deezer: FakeDeezer,
    reccobeats: FakeReccoBeats,
) -> None:
    seed_id = "2vvlzVEXmB6n1f21GSHcEa"
    seed = make_track(
        seed_id,
        name="The City Holds My Heart",
        artist="Ghostly Kisses",
        artist_id="gk",
        isrc="TCADW1803123",
    )
    spotify.add_tracks(seed)
    spotify.track_pages['artist:"Ghostly Kisses"'] = [Page[Track](items=[seed])]
    deezer.add_artist(1, "Ghostly Kisses", titles=["The City Holds My Heart"], related=[2])
    deezer.add_artist(2, "SYML", titles=["Where's My Love", "Mr. Sandman"])
    deezer.add_isrc("TCADW1803123", 1)
    spotify.track_pages['artist:"SYML"'] = [
        Page[Track](
            items=[
                make_track(f"syml{i}", name=name, artist="SYML", artist_id="syml")
                for i, name in enumerate(["Where's My Love", "Mr. Sandman", "Clean Eyes"])
            ]
        )
    ]

    # Dreamy and slow, both of them: the sound is what vouches for SYML.
    for track_id in [seed_id, "syml0", "syml1", "syml2"]:
        reccobeats.features[track_id] = sound(0.3, 0.2, acousticness=0.8, tempo=90)

    await press(dispatcher, bot, BuildCB(source=SourceType.TRACK, value=seed_id, count=50).pack())
    await jobs.wait_idle()

    [playlist] = await playlists_of(database, 40)
    assert (playlist.status, playlist.title) == ("ready", "Inspired by The City Holds My Heart")
    tracks = await tracks_of(database, playlist)
    assert [t.spotify_track_id for t in tracks] == [seed_id, "syml0", "syml1", "syml2"]
    ready = telegram.sent(EditMessageText)[-1]
    assert t("playlists.fewer_tracks", Language.EN, found=4, requested=50) in ready.text


@pytest.mark.parametrize(
    "data",
    [
        "pb:genre:rock:75",  # a size the bot does not offer
        "pb:genre:rock:50:extra",
        "pb:genre:ro ck:50",
        "pb:album:x:50",
    ],
)
async def test_hand_crafted_buttons_create_nothing(
    dispatcher: Dispatcher, bot: Bot, database: Database, data: str
) -> None:
    await press(dispatcher, bot, data)

    assert await playlists_of(database, 40) == []


@pytest.mark.parametrize(
    "source, value",
    [(SourceType.GENRE, "reggaeton"), (SourceType.MOOD, "grumpy"), (SourceType.TRACK, "short")],
)
async def test_unknown_choices_are_refused_before_anything_is_recorded(
    dispatcher: Dispatcher,
    bot: Bot,
    telegram: RecordingSession,
    database: Database,
    source: SourceType,
    value: str,
) -> None:
    await press(dispatcher, bot, BuildCB(source=source, value=value, count=50).pack())

    assert await playlists_of(database, 40) == []
    assert telegram.sent(AnswerCallbackQuery)[-1].text == t("errors.unknown_choice", Language.EN)


async def test_running_a_build_twice_builds_once(
    database: Database,
    spotify: FakeSpotify,
    similarity: SimilaritySources,
    bot: Bot,
    rock: FakeSpotify,
) -> None:
    user = await create_user(database, telegram_id=41)
    async with database.begin() as session:
        playlist = await session.scalar(
            sa.insert(Playlist)
            .values(**column_values(a_pending_playlist(owner_id=user.id)))
            .returning(Playlist)
        )
    assert playlist is not None
    request = BuildRequest(playlist_id=playlist.id, chat_id=41, message_id=1, language=Language.EN)

    await build_playlist(
        database=database, spotify=spotify, similarity=similarity, bot=bot, request=request
    )
    await build_playlist(
        database=database, spotify=spotify, similarity=similarity, bot=bot, request=request
    )

    assert len(spotify.playlists) == 1


async def test_the_stuck_sweep_frees_only_old_builds(database: Database) -> None:
    old_owner = await create_user(database, telegram_id=42)
    new_owner = await create_user(database, telegram_id=43)
    long_ago = datetime.datetime.now(datetime.UTC) - datetime.timedelta(hours=1)
    async with database.begin() as session:
        for row in (
            a_pending_playlist(
                owner_id=old_owner.id, status=PlaylistStatus.BUILDING.value, updated_at=long_ago
            ),
            a_pending_playlist(owner_id=new_owner.id),
        ):
            await session.execute(sa.insert(Playlist).values(**column_values(row)))

    async with database.begin() as session:
        swept = await fail_stuck_playlists(
            session=session, older_than=datetime.timedelta(minutes=15)
        )

    assert swept == 1
    [old] = await playlists_of(database, 42)
    [new] = await playlists_of(database, 43)
    assert (old.status, old.error_code) == ("failed", "interrupted")
    assert new.status == "pending"

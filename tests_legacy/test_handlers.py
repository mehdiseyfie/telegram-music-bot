import math
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

import database_service.database as database
from database_service.database import models
from bot_service.bot.handlers import playlist, search, start
from bot_service.bot.utils import helpers
from bot_service.bot.utils.language import LANGS, get_text


@pytest.fixture
def subscribed(monkeypatch):
    monkeypatch.setattr(start, 'force_subscription', AsyncMock(return_value=True))


# --- helpers.py: channel membership gate ---

@pytest.mark.parametrize('status, expected', [
    ('member', True), ('administrator', True), ('creator', True), ('left', False), ('kicked', False),
])
async def test_check_membership_by_status(make_update, make_context, status, expected):
    assert await helpers.check_membership(make_update(text='hi'), make_context(member_status=status)) is expected


async def test_check_membership_fails_closed_on_api_error(make_update, make_context):
    context = make_context()
    context.bot.get_chat_member.side_effect = RuntimeError('telegram down')

    assert await helpers.check_membership(make_update(text='hi'), context) is False


async def test_force_subscription_prompts_non_member(make_update, make_context, callback_data_of):
    update = make_update(text='hi')

    assert await helpers.force_subscription(update, make_context(member_status='left')) is False
    reply_markup = update.message.reply_text.await_args.kwargs['reply_markup']
    assert 'check_join_status' in callback_data_of(reply_markup)


async def test_force_subscription_passes_member(make_update, make_context):
    update = make_update(text='hi')

    assert await helpers.force_subscription(update, make_context()) is True
    update.message.reply_text.assert_not_awaited()


# --- start.py ---

async def test_show_main_menu_replies_with_menu(subscribed, make_update, make_context, callback_data_of):
    update = make_update(text='/menu')

    await start.show_main_menu(update, make_context({'language': 'en'}))

    kwargs = update.message.reply_text.await_args.kwargs
    assert kwargs['text'] == LANGS['en']['main_menu']
    assert callback_data_of(kwargs['reply_markup']) == ['song', 'artist', 'mood', 'genre', 'change_language']


async def test_show_main_menu_edits_callback_message(subscribed, make_update, make_context):
    update = make_update(callback_data='menu')

    await start.show_main_menu(update, make_context({'language': 'fa'}))

    assert update.callback_query.edit_message_text.await_args.kwargs['text'] == LANGS['fa']['main_menu']


async def test_show_main_menu_stops_for_non_member(monkeypatch, make_update, make_context):
    monkeypatch.setattr(start, 'force_subscription', AsyncMock(return_value=False))
    update = make_update(text='/menu')

    await start.show_main_menu(update, make_context())

    update.message.reply_text.assert_not_awaited()


async def test_start_command_creates_new_user_in_telegram_language(subscribed, monkeypatch, db, session_local, make_update, make_context):
    show_main_menu = AsyncMock()
    monkeypatch.setattr(start, 'show_main_menu', show_main_menu)
    context = make_context()

    await start.start_command(make_update(text='/start', user_id=10, username='dave', language_code='fa-IR'), context)

    stored = db.query(models.User).filter_by(telegram_id=10).one()
    assert (stored.username, stored.language) == ('dave', 'fa')
    assert context.user_data['language'] == 'fa'
    show_main_menu.assert_awaited_once()


async def test_start_command_uses_existing_user_language(subscribed, monkeypatch, db, session_local, make_update, make_context):
    db.add(models.User(id='u-1', telegram_id=1, language='en'))
    db.commit()
    monkeypatch.setattr(start, 'show_main_menu', AsyncMock())
    context = make_context()

    await start.start_command(make_update(text='/start', user_id=1), context)

    assert db.query(models.User).count() == 1
    assert context.user_data['language'] == 'en'


async def test_handle_message_takes_language_from_database(subscribed, db, session_local, make_update, make_context):
    db.add(models.User(id='u-1', telegram_id=10, language='fa'))
    db.commit()
    context = make_context()

    await start.handle_message(make_update(text='hello', user_id=10), context)

    assert context.user_data['language'] == 'fa'


async def test_genre_buttons_first_page(make_update, make_context, callback_data_of):
    update = make_update(callback_data='genre')

    await start.show_genre_buttons(update, make_context())

    kwargs = update.callback_query.edit_message_text.await_args.kwargs
    total_pages = math.ceil(len(start.SPOTIFY_GENRES) / start.GENRES_PER_PAGE)
    assert kwargs['text'].endswith(f'(Page 1/{total_pages}):')
    data = callback_data_of(kwargs['reply_markup'])
    assert [d for d in data if d and d.startswith('genre_') and not d.startswith('genre_page_')] == \
        [f'genre_{g}' for g in start.SPOTIFY_GENRES[:start.GENRES_PER_PAGE]]
    assert 'genre_page_1' in data and not any(d == 'genre_page_-1' for d in data)


async def test_genre_buttons_search_filters(make_update, make_context, callback_data_of):
    update = make_update(text='/genre rock')

    await start.show_genre_buttons(update, make_context(), search_query='rock')

    genres = [d for d in callback_data_of(update.message.reply_text.await_args.kwargs['reply_markup'])
              if d and d.startswith('genre_')]
    assert genres and all('rock' in g for g in genres)


async def test_handle_genre_search_answers_matching_genres(make_update, make_context):
    update = make_update(inline_query='genre:hip')

    await start.handle_genre_search(update, make_context())

    [results] = update.inline_query.answer.await_args.args
    assert [r.id for r in results] == ['hip-hop']


async def test_button_language_choice_registers_unknown_user(subscribed, monkeypatch, db, session_local, make_update, make_context):
    monkeypatch.setattr(start, 'show_main_menu', AsyncMock())
    update = make_update(callback_data='lang_fa', user_id=10)
    context = make_context()

    await start.button(update, context)

    assert db.query(models.User).filter_by(telegram_id=10).one().language == 'fa'
    assert context.user_data['language'] == 'fa'


async def test_button_mood_asks_track_count(subscribed, make_update, make_context, callback_data_of):
    update = make_update(callback_data='mood_happy')

    await start.button(update, make_context())

    reply_markup = update.callback_query.edit_message_text.await_args.kwargs['reply_markup']
    assert callback_data_of(reply_markup) == ['50_mood_happy', '100_mood_happy']


async def test_button_count_choice_creates_playlist(subscribed, monkeypatch, make_update, make_context):
    create = AsyncMock()
    monkeypatch.setattr(start, 'create_playlist_with_count', create)
    update = make_update(callback_data='100_genre_hip-hop')
    context = make_context()

    await start.button(update, context)

    create.assert_awaited_once_with(update, context, 100, 'genre_hip-hop')


async def test_button_genre_page(subscribed, monkeypatch, make_update, make_context):
    show = AsyncMock()
    monkeypatch.setattr(start, 'show_genre_buttons', show)
    update = make_update(callback_data='genre_page_2')

    await start.button(update, make_context())

    assert show.await_args.kwargs == {'page': 2}


# --- search.py ---

async def test_mood_command_lists_moods(make_update, make_context, callback_data_of):
    update = make_update(text='/mood')

    await search.mood_command(update, make_context())

    reply_markup = update.message.reply_text.await_args.kwargs['reply_markup']
    assert callback_data_of(reply_markup) == [
        'mood_happy', 'mood_sad', 'mood_energetic', 'mood_calm', 'mood_romantic', 'mood_angry']


async def test_inline_search_ignores_empty_query(make_update, make_context):
    update = make_update(inline_query='')

    await search.inline_search(update, make_context())

    update.inline_query.answer.assert_not_awaited()


async def test_inline_search_tracks(monkeypatch, db, session_local, make_update, make_context):
    track = {'id': 'abc', 'name': 'Song', 'uri': 'spotify:track:abc',
             'artists': [{'name': 'Artist'}], 'album': {'images': []}}
    spotify_search = AsyncMock(return_value={'tracks': {'items': [track]}})
    monkeypatch.setattr(search, 'cached_spotify_search', spotify_search)
    update = make_update(inline_query='son: Song', user_id=10)

    await search.inline_search(update, make_context())

    spotify_search.assert_awaited_once_with('Song', 'track', 10)
    [results] = update.inline_query.answer.await_args.args
    assert [r.id for r in results] == ['track_abc']
    assert db.query(models.User).filter_by(telegram_id=10).count() == 1  # inline mode registers the user


async def test_inline_search_asks_non_member_to_join(make_update, make_context):
    update = make_update(inline_query='son: Song')

    await search.inline_search(update, make_context(member_status='left'))

    [results] = update.inline_query.answer.await_args.args
    assert [r.id for r in results] == ['join_channel']


# --- playlist.py ---

async def test_chosen_inline_result_offers_track_counts(make_update, make_context, callback_data_of):
    update = make_update(user_id=10)
    update.chosen_inline_result.result_id = 'track_abc'
    context = make_context()

    await playlist.create_playlist_from_inline(update, context)

    kwargs = context.bot.send_message.await_args.kwargs
    assert kwargs['chat_id'] == 10
    assert callback_data_of(kwargs['reply_markup']) == ['50_track_abc', '100_track_abc']


@pytest.fixture
def playlist_deps(monkeypatch):
    deps = SimpleNamespace(
        get_or_create_user=MagicMock(return_value=SimpleNamespace(id='u-1', username='alice')),
        # Full track objects, as /search returns them
        create_playlist_from_genre=AsyncMock(return_value=[
            {'id': 'a', 'uri': 'spotify:track:a', 'name': 'A', 'artists': [{'name': 'X'}], 'album': {'name': 'L'}, 'duration_ms': 1},
            {'id': 'b', 'uri': 'spotify:track:b', 'name': 'B', 'artists': [], 'album': None, 'duration_ms': 2},
        ]),
        create_playlist_from_artist=AsyncMock(return_value=[{'id': 'a', 'uri': 'spotify:track:a'}]),
        create_playlist_from_mood=AsyncMock(return_value=[{'id': 'a', 'uri': 'spotify:track:a'}]),
        create_playlist_from_song=AsyncMock(return_value=[{'id': 'a', 'uri': 'spotify:track:a'}]),
        create_playlist=AsyncMock(return_value='https://open.spotify.com/playlist/p1'),
        create_playlist_for_database=MagicMock(return_value=SimpleNamespace(spotify_playlist_id='p1')),
        create_playlist_tracks_bulk=MagicMock(),
        update_playlist_track_count=MagicMock(),
        sp=MagicMock(),
    )
    for name, value in vars(deps).items():
        monkeypatch.setattr(playlist, name, value)
    monkeypatch.setattr(database, 'SessionLocal', MagicMock())
    return deps


async def test_create_playlist_with_count_for_genre(playlist_deps, make_update, make_context):
    update = make_update(callback_data='50_genre_rock')

    await playlist.create_playlist_with_count(update, make_context({'language': 'en'}), 50, 'genre_rock')

    playlist_deps.create_playlist_from_genre.assert_awaited_once_with('rock', target_count=50)
    assert playlist_deps.get_or_create_user.call_args.args[1:] == (1, 'alice', None)
    playlist_deps.sp.tracks.assert_not_called()  # rows come from the search results
    rows = playlist_deps.create_playlist_tracks_bulk.call_args.args[1]
    assert [(r['spotify_track_id'], r['artist'], r['album']) for r in rows] == \
        [('a', 'X', 'L'), ('b', 'Unknown Artist', 'Unknown Album')]
    playlist_deps.update_playlist_track_count.assert_called_once()
    assert playlist_deps.update_playlist_track_count.call_args.args[1:] == ('p1', 2)
    text = update.callback_query.edit_message_text.await_args.kwargs['text']
    assert 'https://open.spotify.com/playlist/p1' in text


@pytest.mark.parametrize('callback, source, expected_args, name', [
    ('mood_happy', 'create_playlist_from_mood', ('happy',), 'Happy Mood Playlist (1 tracks)'),
    ('artist_ar1', 'create_playlist_from_artist', ('Some Artist',), 'Playlist inspired by Some Artist (1 tracks)'),
    ('song_t1', 'create_playlist_from_song', ('t1',), 'Playlist inspired by Some Song (1 tracks)'),
])
async def test_create_playlist_with_count_sources_tracks_from_search(playlist_deps, make_update, make_context,
                                                                     callback, source, expected_args, name):
    playlist_deps.sp.artist.return_value = {'name': 'Some Artist'}
    playlist_deps.sp.track.return_value = {'name': 'Some Song'}
    update = make_update(callback_data=f'50_{callback}')

    await playlist.create_playlist_with_count(update, make_context({'language': 'en'}), 50, callback)

    getattr(playlist_deps, source).assert_awaited_once_with(*expected_args, target_count=50)
    playlist_deps.create_playlist.assert_awaited_once_with(name, ['spotify:track:a'])
    playlist_deps.sp.recommendations.assert_not_called()


async def test_create_playlist_with_count_tells_user_when_fewer_tracks_found(playlist_deps, make_update, make_context):
    update = make_update(callback_data='50_genre_rock')

    await playlist.create_playlist_with_count(update, make_context({'language': 'en'}), 50, 'genre_rock')

    playlist_deps.create_playlist.assert_awaited_once_with('Rock Genre Playlist (2 tracks)', ['spotify:track:a', 'spotify:track:b'])
    text = update.callback_query.edit_message_text.await_args.kwargs['text']
    assert 'only found 2 of the 50 tracks' in text


async def test_create_playlist_with_count_creates_nothing_when_search_finds_nothing(playlist_deps, make_update, make_context):
    playlist_deps.create_playlist_from_genre.return_value = []
    update = make_update(callback_data='50_genre_rock')

    await playlist.create_playlist_with_count(update, make_context({'language': 'en'}), 50, 'genre_rock')

    playlist_deps.create_playlist.assert_not_awaited()
    playlist_deps.create_playlist_for_database.assert_not_called()
    text = update.callback_query.edit_message_text.await_args.kwargs['text']
    assert text == LANGS['en']['playlist_no_tracks']


async def test_create_playlist_with_count_reports_failure(playlist_deps, make_update, make_context):
    playlist_deps.create_playlist_from_genre.side_effect = RuntimeError('spotify down')
    update = make_update(callback_data='50_genre_rock')

    await playlist.create_playlist_with_count(update, make_context(), 50, 'genre_rock')

    playlist_deps.create_playlist.assert_not_awaited()
    assert update.callback_query.edit_message_text.await_args.kwargs['text'].startswith('Oops!')


# --- language.py ---

def test_get_text_falls_back_to_english_then_placeholder():
    assert get_text({'language': 'fa'}, 'main_menu') == LANGS['fa']['main_menu']
    assert get_text({'language': 'xx'}, 'main_menu') == LANGS['en']['main_menu']
    assert get_text({'language': 'en'}, 'no_such_key')

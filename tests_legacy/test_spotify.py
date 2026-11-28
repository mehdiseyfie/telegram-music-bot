import json
import pathlib
import re
from unittest.mock import AsyncMock, MagicMock

import pytest
from spotipy.oauth2 import SpotifyOauthError

import config
from bot_service.bot.handlers import playlist
from bot_service.bot.services import spotify as bot_spotify
from spotify_service.spotify import api, cache


@pytest.fixture
def bot_sp(monkeypatch):
    sp = MagicMock()
    monkeypatch.setattr(bot_spotify, 'sp', sp)
    return sp


# --- bot_service/bot/services/spotify.py ---

def search_page(ids, has_next=True):
    """One /search response page; None ids stand for the null items search sometimes returns."""
    items = [None if i is None else {'id': i, 'uri': f'spotify:track:{i}', 'name': i.upper()} for i in ids]
    return {'tracks': {'items': items, 'next': 'more' if has_next else None}}


def page_of(prefix, n=10):
    return [f'{prefix}{i}' for i in range(n)]


async def test_search_tracks_paginates_by_ten_and_stops_at_target(bot_sp):
    bot_sp.search.side_effect = [search_page(page_of('a')), search_page(page_of('b')), search_page(page_of('c'))]

    tracks = await bot_spotify.search_tracks(['genre:"rock"'], 25)

    assert [t['id'] for t in tracks] == page_of('a') + page_of('b') + page_of('c', 5)
    assert [c.kwargs for c in bot_sp.search.call_args_list] == [
        {'q': 'genre:"rock"', 'type': 'track', 'limit': 10, 'offset': offset} for offset in (0, 10, 20)]


async def test_search_tracks_dedupes_and_skips_null_items(bot_sp):
    bot_sp.search.side_effect = [search_page(['a', 'b', None, 'a'] + page_of('x', 6)),
                                 search_page(['b', 'c'], has_next=False)]

    tracks = await bot_spotify.search_tracks(['q'], 50)

    assert [t['id'] for t in tracks] == ['a', 'b'] + page_of('x', 6) + ['c']


async def test_search_tracks_returns_what_it_found_when_results_run_out(bot_sp):
    bot_sp.search.side_effect = [search_page(page_of('a')), search_page(['b1', 'b2'], has_next=False)]

    tracks = await bot_spotify.search_tracks(['q'], 100)

    assert len(tracks) == 12
    assert bot_sp.search.call_count == 2


async def test_search_tracks_stops_when_spotify_reports_no_next_page(bot_sp):
    bot_sp.search.return_value = search_page(page_of('a'), has_next=False)

    assert len(await bot_spotify.search_tracks(['q'], 100)) == 10
    bot_sp.search.assert_called_once()


async def test_search_tracks_respects_spotify_offset_limit(bot_sp):
    pages = iter(range(1000))
    bot_sp.search.side_effect = lambda **kwargs: search_page(page_of(f'p{next(pages)}-'))

    tracks = await bot_spotify.search_tracks(['q'], 5000)

    assert len(tracks) == 1000
    assert bot_sp.search.call_args.kwargs['offset'] == 990


async def test_search_tracks_takes_pages_from_each_query_in_turn(bot_sp):
    pages = {'q1': [search_page(page_of('a')), search_page(page_of('c'))],
             'q2': [search_page(['b1'], has_next=False)]}
    bot_sp.search.side_effect = lambda q, **kwargs: pages[q].pop(0)

    tracks = await bot_spotify.search_tracks(['q1', 'q2'], 15)

    assert [t['id'] for t in tracks] == page_of('a') + ['b1'] + page_of('c', 4)
    assert [c.kwargs['q'] for c in bot_sp.search.call_args_list] == ['q1', 'q2', 'q1']


async def test_search_tracks_with_no_results(bot_sp):
    bot_sp.search.return_value = search_page([], has_next=False)

    assert await bot_spotify.search_tracks(['q'], 50) == []


@pytest.mark.parametrize('genre, queries', [
    ('rock', ['genre:"rock"']),
    ('hip-hop', ['genre:"hip-hop"', 'genre:"hip hop"']),
])
async def test_create_playlist_from_genre_searches_genre_filter(monkeypatch, genre, queries):
    search_tracks = AsyncMock(return_value=[{'id': 'a'}])
    monkeypatch.setattr(bot_spotify, 'search_tracks', search_tracks)

    assert await bot_spotify.create_playlist_from_genre(genre, target_count=50) == [{'id': 'a'}]
    search_tracks.assert_awaited_once_with(queries, 50)


async def test_create_playlist_from_artist_quotes_name(monkeypatch):
    search_tracks = AsyncMock(return_value=[])
    monkeypatch.setattr(bot_spotify, 'search_tracks', search_tracks)

    await bot_spotify.create_playlist_from_artist('The "Real" Band', target_count=10)

    search_tracks.assert_awaited_once_with(['artist:"The Real Band"'], 10)


def test_mood_queries_cover_every_mood_button():
    moods = ["Happy", "Sad", "Energetic", "Calm", "Romantic", "Angry"]  # search.mood_command

    assert sorted(bot_spotify.MOOD_QUERIES) == sorted(m.lower() for m in moods)
    assert all(bot_spotify.MOOD_QUERIES.values())


@pytest.mark.parametrize('mood, queries', [
    ('happy', bot_spotify.MOOD_QUERIES['happy']),
    ('Angry', bot_spotify.MOOD_QUERIES['angry']),
    ('unknown', ['unknown']),
])
async def test_create_playlist_from_mood_uses_mood_queries(monkeypatch, mood, queries):
    search_tracks = AsyncMock(return_value=[])
    monkeypatch.setattr(bot_spotify, 'search_tracks', search_tracks)

    await bot_spotify.create_playlist_from_mood(mood, target_count=50)

    search_tracks.assert_awaited_once_with(queries, 50)


async def test_create_playlist_from_song_uses_seed_artist_and_genres(bot_sp, monkeypatch):
    seed = {'id': 'seed', 'uri': 'spotify:track:seed', 'name': 'Seed', 'artists': [{'id': 'ar1', 'name': 'Artist'}]}
    bot_sp.track.return_value = seed
    bot_sp.artist.return_value = {'genres': ['indie rock', 'dream pop', 'shoegaze']}
    search_tracks = AsyncMock(return_value=[{'id': 'x'}, {'id': 'seed'}, {'id': 'y'}])
    monkeypatch.setattr(bot_spotify, 'search_tracks', search_tracks)

    tracks = await bot_spotify.create_playlist_from_song('seed', target_count=3)

    assert [t['id'] for t in tracks] == ['seed', 'x', 'y']
    search_tracks.assert_awaited_once_with(['artist:"Artist"', 'genre:"indie rock"', 'genre:"dream pop"'], 3)
    bot_sp.artist.assert_called_once_with('ar1')


async def test_create_playlist_from_song_without_artist_genres(bot_sp, monkeypatch):
    bot_sp.track.return_value = {'id': 'seed', 'name': 'Seed', 'artists': [{'id': 'ar1', 'name': 'Artist'}]}
    bot_sp.artist.return_value = {'genres': []}
    search_tracks = AsyncMock(return_value=[])
    monkeypatch.setattr(bot_spotify, 'search_tracks', search_tracks)

    assert [t['id'] for t in await bot_spotify.create_playlist_from_song('seed', target_count=5)] == ['seed']
    search_tracks.assert_awaited_once_with(['artist:"Artist"'], 5)


@pytest.mark.parametrize('count, chunks', [(1, [1]), (100, [100]), (250, [100, 100, 50])])
async def test_create_playlist_adds_items_in_chunks_of_100(bot_sp, count, chunks):
    bot_sp.current_user_playlist_create.return_value = {'id': 'p1', 'external_urls': {'spotify': 'url'}}
    uris = [f'spotify:track:{i}' for i in range(count)]

    await bot_spotify.create_playlist('Mix', uris)

    calls = bot_sp.playlist_add_items.call_args_list
    assert [len(c.args[1]) for c in calls] == chunks
    assert [uri for c in calls for uri in c.args[1]] == uris
    assert all(c.args[0] == 'p1' for c in calls)


async def test_create_playlist_refuses_empty_track_list(bot_sp):
    with pytest.raises(ValueError):
        await bot_spotify.create_playlist('Mix', [])

    bot_sp.current_user_playlist_create.assert_not_called()


# Endpoints that Development Mode removed or restricts (#2)
REMOVED_CALLS = re.compile(r'\bsp\.(recommendations|audio_features|artist_related_artists|artist_top_tracks|user_playlist_create'
                           r'|tracks|artists|albums)\b'
                           r'|cached_get_recommendations')


@pytest.mark.parametrize('module', [bot_spotify, playlist])
def test_bot_does_not_call_removed_endpoints(module):
    assert not REMOVED_CALLS.findall(pathlib.Path(module.__file__).read_text(encoding='utf-8'))


@pytest.fixture
def bot_redis(monkeypatch):
    redis = AsyncMock()
    redis.get.return_value = None
    monkeypatch.setattr(bot_spotify, 'get_redis_client', AsyncMock(return_value=redis))
    return redis


async def test_cached_spotify_search_returns_cached_value(bot_sp, bot_redis):
    bot_redis.get.return_value = json.dumps({'cached': True})

    assert await bot_spotify.cached_spotify_search('q', 'track', 10) == {'cached': True}
    bot_sp.search.assert_not_called()


async def test_cached_spotify_search_stores_miss(bot_sp, bot_redis):
    bot_sp.search.return_value = {'tracks': {'items': []}}

    assert await bot_spotify.cached_spotify_search('q', 'artist', 10) == {'tracks': {'items': []}}
    bot_sp.search.assert_called_once_with(q='q', type='artist', limit=10)
    bot_redis.setex.assert_awaited_once_with('spotify_search:q:artist:10', bot_spotify.SEARCH_CACHE_TTL,
                                             json.dumps({'tracks': {'items': []}}))


async def test_cached_spotify_search_works_without_redis(bot_sp, bot_redis):
    bot_redis.get.side_effect = ConnectionError('redis down')
    bot_sp.search.return_value = {'fresh': 1}

    assert await bot_spotify.cached_spotify_search('q', 'track', 10) == {'fresh': 1}
    bot_sp.search.assert_called_once()  # Spotify is asked once, not again after the Redis error
    bot_redis.setex.assert_not_awaited()


def test_client_uses_the_bots_refresh_token():
    auth = bot_spotify.sp.auth_manager

    assert isinstance(auth, bot_spotify.RefreshTokenAuth)
    assert auth.cache_handler.get_cached_token()['refresh_token'] == 'test-refresh-token'
    assert auth.scope == auth._normalize_scope(config.SPOTIFY_SCOPE)


def test_refresh_token_auth_never_prompts_for_login():
    with pytest.raises(SpotifyOauthError, match='spotify_auth.py'):
        bot_spotify.auth_manager.get_auth_response()


def test_expired_token_is_refreshed_with_stored_refresh_token(monkeypatch):
    refreshed = {'access_token': 'fresh', 'refresh_token': 'test-refresh-token', 'expires_at': 2**40,
                 'scope': config.SPOTIFY_SCOPE}
    refresh = MagicMock(return_value=refreshed)
    monkeypatch.setattr(bot_spotify.auth_manager, 'refresh_access_token', refresh)

    assert bot_spotify.auth_manager.get_access_token(as_dict=False) == 'fresh'
    refresh.assert_called_once_with('test-refresh-token')


async def test_create_playlist_returns_url(bot_sp):
    bot_sp.current_user_playlist_create.return_value = {
        'id': 'p1', 'external_urls': {'spotify': 'https://open.spotify.com/playlist/p1'}}

    url = await bot_spotify.create_playlist('My Mix', ['spotify:track:a'])

    assert url == 'https://open.spotify.com/playlist/p1'
    assert bot_sp.current_user_playlist_create.call_args.args == ('My Mix',)
    bot_sp.user_playlist_create.assert_not_called()
    bot_sp.playlist_add_items.assert_called_once_with('p1', ['spotify:track:a'])


# --- spotify_service/spotify ---

async def test_api_search_track_calls_spotify(monkeypatch):
    sp = MagicMock()
    sp.search.return_value = {'tracks': {'items': []}}
    monkeypatch.setattr(api, 'sp', sp)

    assert await api.search_track('hello') == {'tracks': {'items': []}}
    sp.search.assert_called_once_with(q='hello', type='track', limit=10)


@pytest.fixture
def redis(monkeypatch):
    redis = AsyncMock()
    redis.get.return_value = None
    monkeypatch.setattr(cache, 'get_redis_pool', AsyncMock(return_value=redis))
    return redis


async def test_cached_operation_returns_cached_value(redis):
    redis.get.return_value = json.dumps({'cached': True})
    operation = AsyncMock()

    assert await cache.cached_operation(operation, 'key') == {'cached': True}
    operation.assert_not_awaited()


async def test_cached_operation_stores_miss(redis):
    operation = AsyncMock(return_value={'fresh': 1})

    assert await cache.cached_operation(operation, 'key', 'arg') == {'fresh': 1}
    operation.assert_awaited_once_with('arg')
    redis.setex.assert_awaited_once_with('key', cache.CACHE_EXPIRATION, json.dumps({'fresh': 1}))


async def test_cached_operation_falls_back_when_redis_fails(redis):
    redis.get.side_effect = ConnectionError('redis down')
    operation = AsyncMock(return_value={'fresh': 1})

    assert await cache.cached_operation(operation, 'key') == {'fresh': 1}
    operation.assert_awaited_once()


async def test_cached_spotify_search_key(monkeypatch):
    cached_operation = AsyncMock(return_value={})
    monkeypatch.setattr(cache, 'cached_operation', cached_operation)

    await cache.cached_spotify_search('q', 'artist', 5)

    cached_operation.assert_awaited_once_with(cache.spotify_search, 'spotify_search:q:artist:5', 'q', 'artist', 5)

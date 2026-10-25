import json
from unittest.mock import AsyncMock, MagicMock

import pytest
from spotipy.oauth2 import SpotifyOauthError

import config
from bot_service.bot.services import spotify as bot_spotify
from spotify_service.spotify import api, cache


@pytest.fixture
def bot_sp(monkeypatch):
    sp = MagicMock()
    monkeypatch.setattr(bot_spotify, 'sp', sp)
    return sp


# --- bot_service/bot/services/spotify.py ---

def test_calculate_similarity():
    features = {'danceability': 0.5, 'energy': 0.5, 'valence': 0.5, 'acousticness': 0.5, 'instrumentalness': 0.5}

    assert bot_spotify.calculate_similarity(features, features) == 1.0
    assert bot_spotify.calculate_similarity(features, {**features, 'energy': 1.0}) == pytest.approx(0.9)


async def test_get_recommendations_trims_seeds_and_filters_params(bot_sp):
    bot_sp.recommendations.return_value = {'tracks': [{'id': 'a'}, {'id': 'b'}]}

    result = await bot_spotify.get_recommendations(
        seed_tracks=['t1', 't2', 't3'], seed_artists=['a1', 'a2'], seed_genres=['rock', 'pop', 'jazz'],
        limit=10, target_energy=0.7, target_valence=3, min_popularity=40, unknown=1)

    assert result == ['a', 'b']
    bot_sp.recommendations.assert_called_once_with(
        limit=20, seed_tracks=['t1', 't2'], seed_artists=['a1'], seed_genres=['rock', 'pop'],
        target_energy=0.7, min_popularity=40)


async def test_create_playlist_from_genre_dedupes_and_caps(monkeypatch):
    get_recommendations = AsyncMock(side_effect=[['a', 'b'], ['b', 'c', 'd']])
    monkeypatch.setattr(bot_spotify, 'get_recommendations', get_recommendations)

    tracks = await bot_spotify.create_playlist_from_genre('rock', target_count=3)

    assert len(tracks) == 3 and set(tracks) <= {'a', 'b', 'c', 'd'}
    assert get_recommendations.await_count == 2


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

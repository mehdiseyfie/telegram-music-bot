#local spotify.py
import logging
import spotipy
from spotipy.oauth2 import SpotifyOAuth
from spotipy.cache_handler import MemoryCacheHandler
from spotipy.oauth2 import SpotifyOauthError
from config import SPOTIFY_CLIENT_ID, SPOTIFY_CLIENT_SECRET, SPOTIFY_REDIRECT_URI, SPOTIFY_REFRESH_TOKEN, SPOTIFY_SCOPE, require_spotify_credentials
import asyncio
from spotify_service.spotify.redis_client import get_redis_client
import json


logger = logging.getLogger(__name__)


class RefreshTokenAuth(SpotifyOAuth):
    """SpotifyOAuth that only refreshes the stored token and never falls back to an interactive login."""

    def get_auth_response(self, open_browser=None):
        raise SpotifyOauthError("The Spotify refresh token is invalid or lacks the required scope; "
                                "run scripts/spotify_auth.py and update SPOTIFY_REFRESH_TOKEN")


require_spotify_credentials('SPOTIFY_REFRESH_TOKEN')
# The bot acts as its own Spotify account (playlists need a user, not just an app).
# The seeded token is already expired, so spotipy refreshes it on the first call and whenever it expires.
auth_manager = RefreshTokenAuth(
    client_id=SPOTIFY_CLIENT_ID,
    client_secret=SPOTIFY_CLIENT_SECRET,
    redirect_uri=SPOTIFY_REDIRECT_URI,
    scope=SPOTIFY_SCOPE,
    cache_handler=MemoryCacheHandler(token_info={
        'access_token': None, 'refresh_token': SPOTIFY_REFRESH_TOKEN, 'expires_at': 0, 'scope': SPOTIFY_SCOPE}),
    open_browser=False,
)

# One client for everything: the user token covers search as well as playlist writes
sp = spotipy.Spotify(auth_manager=auth_manager)

# Development Mode leaves only /search for finding tracks (no recommendations, audio
# features, top tracks or related artists), and caps it at 10 results per request.
SEARCH_PAGE_SIZE = 10
SEARCH_MAX_OFFSET = 1000  # Spotify rejects offset + limit beyond this
SEARCH_CACHE_TTL = 3600
PLAYLIST_ADD_LIMIT = 100  # POST /playlists/{id}/items takes at most 100 URIs per request

# Search queries for each mood offered by mood_command; tracks are drawn from them in turn
MOOD_QUERIES = {
    'happy': ['genre:"dance pop"', 'genre:"pop"', 'happy'],
    'sad': ['genre:"acoustic pop"', 'genre:"singer-songwriter"', 'sad'],
    'energetic': ['genre:"edm"', 'genre:"electro house"', 'energetic'],
    'calm': ['genre:"ambient"', 'genre:"new age"', 'calm'],
    'romantic': ['genre:"r&b"', 'genre:"soul"', 'love songs'],
    'angry': ['genre:"metal"', 'genre:"hard rock"', 'genre:"punk"'],
}


def _field_query(field, value):
    value = value.replace('"', '')  # a quote would end the field filter early
    return f'{field}:"{value}"'


def genre_queries(genre):
    # The genre list uses seed slugs ("hip-hop"); artist genres are often spelled with spaces ("hip hop")
    queries = [_field_query('genre', genre)]
    if '-' in genre:
        queries.append(_field_query('genre', genre.replace('-', ' ')))
    return queries


async def search_tracks(queries, target_count):
    """Up to target_count unique tracks for the queries, fetched one page of 10 at a time, taking
    a page from each query in turn. Returns fewer when the queries run out of results."""
    tracks, seen = [], set()
    offsets = dict.fromkeys(queries, 0)  # the queries that still have results
    while offsets and len(tracks) < target_count:
        for query in list(offsets):
            offset = offsets[query]
            page = (await asyncio.to_thread(sp.search, q=query, type='track', limit=SEARCH_PAGE_SIZE, offset=offset))['tracks']
            items = page['items']
            for track in items:
                if track and track.get('id') and track['id'] not in seen:  # search can return null items
                    seen.add(track['id'])
                    tracks.append(track)
                    if len(tracks) == target_count:
                        return tracks
            offset += SEARCH_PAGE_SIZE
            if len(items) < SEARCH_PAGE_SIZE or not page.get('next') or offset + SEARCH_PAGE_SIZE > SEARCH_MAX_OFFSET:
                del offsets[query]
            else:
                offsets[query] = offset
    return tracks


async def create_playlist_from_genre(genre, target_count=100):
    tracks = await search_tracks(genre_queries(genre), target_count)
    logger.info(f"{len(tracks)} tracks found for genre {genre}")
    return tracks


async def create_playlist_from_artist(artist_name, target_count=100):
    tracks = await search_tracks([_field_query('artist', artist_name)], target_count)
    logger.info(f"{len(tracks)} tracks found for artist {artist_name}")
    return tracks


async def create_playlist_from_mood(mood, target_count=100):
    # An unknown mood (e.g. hand-crafted callback data) is searched as a plain keyword
    tracks = await search_tracks(MOOD_QUERIES.get(mood.lower(), [mood]), target_count)
    logger.info(f"{len(tracks)} tracks found for mood {mood}")
    return tracks


async def create_playlist_from_song(track_id, target_count=100):
    """The seed track, then tracks by its first artist mixed with tracks from that artist's genres."""
    try:
        seed_track = await asyncio.to_thread(sp.track, track_id)
        seed_artist = seed_track['artists'][0]
        artist_genres = (await asyncio.to_thread(sp.artist, seed_artist['id'])).get('genres') or []
        logger.info(f"Seed track: {seed_track['name']} by {seed_artist['name']}, genres: {artist_genres[:2]}")

        queries = [_field_query('artist', seed_artist['name'])]
        for genre in artist_genres[:2]:
            queries.append(_field_query('genre', genre))
        tracks = [seed_track] + [track for track in await search_tracks(queries, target_count) if track['id'] != seed_track['id']]
        return tracks[:target_count]
    except Exception as e:
        logger.error(f"Unexpected error in create_playlist_from_song: {str(e)}")
        raise


async def cached_spotify_search(query, search_type, limit=SEARCH_PAGE_SIZE):
    """sp.search for inline mode, cached in Redis for an hour. Without Redis it just asks Spotify."""
    cache_key = f"spotify_search:{query}:{search_type}:{limit}"
    redis = None
    try:
        redis = await get_redis_client()
        cached = await redis.get(cache_key)
        if cached:
            return json.loads(cached)
    except Exception as e:
        logger.warning(f"Redis unavailable for search cache: {str(e)}")
        redis = None

    result = await asyncio.to_thread(sp.search, q=query, type=search_type, limit=limit)
    if redis is not None:
        try:
            await redis.setex(cache_key, SEARCH_CACHE_TTL, json.dumps(result))
        except Exception as e:
            logger.warning(f"Could not cache search result: {str(e)}")
    return result


async def create_playlist(name, tracks):
    if not tracks:
        raise ValueError("Refusing to create an empty playlist")
    try:
        # POST /me/playlists: Development Mode no longer allows POST /users/{id}/playlists
        playlist = await asyncio.to_thread(sp.current_user_playlist_create, name, public=True, description="Created by @AR_MUSICLAND_BOT")
        for start in range(0, len(tracks), PLAYLIST_ADD_LIMIT):
            await asyncio.to_thread(sp.playlist_add_items, playlist['id'], tracks[start:start + PLAYLIST_ADD_LIMIT])
        logger.info(f"Playlist successfully created: {playlist['external_urls']['spotify']}")
        return playlist['external_urls']['spotify']
    except Exception as e:
        logger.error(f"Error in create_playlist: {str(e)}")
        raise
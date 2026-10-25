"""One-time helper: log in as the bot's Spotify account and print its refresh token.

Run it yourself, from the project root, on a machine with a browser:

    python scripts/spotify_auth.py

It reads SPOTIFY_CLIENT_ID, SPOTIFY_CLIENT_SECRET and SPOTIFY_REDIRECT_URI from .env
(importing config also needs the DB_* settings). Put the printed value in .env as
SPOTIFY_REFRESH_TOKEN. The redirect URI must be registered in the Spotify app's
settings exactly as written, and must be a loopback IP such as
http://127.0.0.1:8888/callback; Spotify no longer accepts "localhost".
"""
import os
import sys
from urllib.parse import urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import spotipy
from spotipy.cache_handler import MemoryCacheHandler
from spotipy.oauth2 import SpotifyOAuth

from config import SPOTIFY_CLIENT_ID, SPOTIFY_CLIENT_SECRET, SPOTIFY_REDIRECT_URI, SPOTIFY_SCOPE, require_spotify_credentials


def main():
    require_spotify_credentials('SPOTIFY_REDIRECT_URI')
    if urlparse(SPOTIFY_REDIRECT_URI).hostname == 'localhost':
        sys.exit("SPOTIFY_REDIRECT_URI uses 'localhost', which Spotify rejects; "
                 "use a loopback IP such as http://127.0.0.1:8888/callback")

    auth = SpotifyOAuth(
        client_id=SPOTIFY_CLIENT_ID,
        client_secret=SPOTIFY_CLIENT_SECRET,
        redirect_uri=SPOTIFY_REDIRECT_URI,
        scope=SPOTIFY_SCOPE,
        cache_handler=MemoryCacheHandler(),  # print the token instead of writing a .cache file
        show_dialog=True,  # always show the consent page, so you can check which account you are logged in as
    )
    # Opens the browser (or prints the URL) and waits for Spotify to redirect back
    access_token = auth.get_access_token(auth.get_auth_response(), as_dict=False, check_cache=False)
    token_info = auth.cache_handler.get_cached_token()

    me = spotipy.Spotify(auth=access_token).me()
    print(f"Authorised as {me.get('display_name') or me['id']} (product: {me.get('product', 'unknown')})", file=sys.stderr)
    print(f"SPOTIFY_REFRESH_TOKEN={token_info['refresh_token']}")


if __name__ == '__main__':
    main()

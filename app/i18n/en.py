"""English messages. Keys are `<area>.<name>`; keep `fa.py` in step."""

MESSAGES: dict[str, str] = {
    # Main menu
    "menu.title": (
        "🚀 <b>Main Menu</b>\n\n"
        "How would you like to explore music today? Choose one of the options below:"
    ),
    "menu.discover_songs": "🎵 Discover Songs",
    "menu.explore_artists": "🎤 Explore Artists",
    "menu.playlist_by_mood": "😊 Playlist by Mood",
    "menu.dive_into_genres": "🎸 Dive into Genres",
    "menu.change_language": "🌐 Change Language",
    "menu.back": "🔙 Back to Main Menu",
    "menu.coming_soon": "This part of the bot is being rebuilt and will be back soon.",
    # Language
    "language.prompt": "🌐 <b>Language</b>\n\nPlease select your language:",
    "language.changed": "Language set to English.",
    # Playlists
    "playlists.choose_size": "How many tracks should your playlist have?",
    "playlists.size": "{count} tracks",
    "playlists.building": "⏳ Building your playlist… This can take up to a minute.",
    "playlists.ready": "🎉 Your playlist <b>{title}</b> is ready!",
    "playlists.fewer_tracks": "Spotify only had {found} of the {requested} tracks you asked for.",
    "playlists.open": "🎧 Open in Spotify",
    "playlists.another": "🔁 Make another one",
    "playlists.in_flight": "Your previous playlist is still being built. Please wait for it to finish.",
    "playlists.no_tracks": "Spotify found no tracks for this choice, so no playlist was created. Try another one!",
    "playlists.rate_limited": "Spotify is busy right now. Please try again in a minute.",
    "playlists.spotify_unavailable": "Spotify is not answering right now. Please try again in a few minutes.",
    "playlists.failed": "Something went wrong while building your playlist. Please try again.",
    # Errors
    "errors.generic": "Something went wrong on our side. Please try again in a moment.",
    "errors.user_not_found": "We could not find your account. Send /start and try again.",
    "errors.unknown_choice": "That choice is not available any more. Please pick again from the menu.",
}

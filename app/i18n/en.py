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
    # Language
    "language.prompt": "🌐 <b>Language</b>\n\nPlease select your language:",
    "language.changed": "Language set to English.",
    # Browsing
    "catalog.songs_prompt": "🎵 <b>Discover songs</b>\n\nTap the button below and type a song name, then pick a song to build a playlist around it.\n\nThis works in any chat too: type @{bot} followed by a song name.",
    "catalog.search_songs": "🔍 Search songs",
    "catalog.artists_prompt": "🎤 <b>Explore artists</b>\n\nTap the button below and type an artist's name, then pick the artist to build a playlist from their music.\n\nIn any chat: type @{bot} artist: followed by a name.",
    "catalog.search_artists": "🔍 Search artists",
    "catalog.moods_title": "😊 <b>Playlist by mood</b>\n\nHow are you feeling?",
    "catalog.mood.happy": "😊 Happy",
    "catalog.mood.sad": "😢 Sad",
    "catalog.mood.energetic": "⚡ Energetic",
    "catalog.mood.calm": "🌿 Calm",
    "catalog.mood.romantic": "❤️ Romantic",
    "catalog.mood.angry": "😠 Angry",
    "catalog.genres_title": "🎸 <b>Genres</b> (page {page} of {pages})\n\nPick a genre, or search for one.",
    "catalog.search_genres": "🔍 Search genres",
    "catalog.previous": "◀️ Previous",
    "catalog.next": "Next ▶️",
    "catalog.make_playlist": "✨ Make a playlist from this",
    "catalog.inline_track": "🎵 <b>{name}</b> — {artist}",
    "catalog.inline_artist": "🎤 <b>{name}</b>",
    "catalog.inline_artist_description": "Artist · tap to share, then make a playlist",
    "catalog.inline_genre": "🎸 <b>{name}</b>",
    "catalog.inline_genre_description": "Make a {name} playlist",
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
    # Channel membership
    "subscription.required": "📢 <b>Join our channel</b>\n\nTo use this bot, please join our channel first, then tap “I've joined”.",
    "subscription.join_button": "📢 Join the channel",
    "subscription.check_button": "✅ I've joined",
    "subscription.thanks": "Thanks for joining! 🎉",
    "subscription.not_yet": "You haven't joined the channel yet. Join it, then tap “I've joined” again.",
    "subscription.inline_button": "Join our channel to use this bot",
    # Errors
    "errors.rate_limited": "You're going a bit fast! Please wait {seconds} seconds and try again.",
    "errors.generic": "Something went wrong on our side. Please try again in a moment.",
    "errors.user_not_found": "We could not find your account. Send /start and try again.",
    "errors.unknown_choice": "That choice is not available any more. Please pick again from the menu.",
}

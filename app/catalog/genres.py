"""The genres offered in the genre menu and inline genre search.

Ported from the legacy bot, which used Spotify's old recommendation seed
genres. Those are slugs ("hip-hop"), and some are not artist genres at all
("new-release", "movies"), so a `genre:"..."` search for them finds little or
nothing. `python -m cli check-genres` searches each one live and reports the
thin ones.

Pruned on 2026-12-01 from that check: every genre with fewer than 50 tracks
(not enough for the smallest playlist) was removed. Some of those are popular
genres that Spotify's artist-genre filter just spells differently or barely
tags (reggaeton, salsa, bossa nova, drum and bass); bring one back with a
better query in `app/catalog/sources.py` and a fresh check, not by re-adding
the slug alone.
"""

from __future__ import annotations

# Removed on 2026-12-01, fewer than 50 tracks found:
#   bossanova, breakbeat, chicago-house, dancehall, disney, drum-and-bass, forro, happy,
#   hardstyle, holidays, j-idol, metal-misc, movies, new-release, pagode, philippines-opm,
#   post-dubstep, rainy-day, reggaeton, road-trip, sad, salsa, show-tunes, soundtracks, study,
#   summer, trip-hop, work-out

GENRES: tuple[str, ...] = (
    "acoustic",
    "afrobeat",
    "alt-rock",
    "alternative",
    "ambient",
    "anime",
    "black-metal",
    "bluegrass",
    "blues",
    "brazil",
    "british",
    "cantopop",
    "children",
    "chill",
    "classical",
    "club",
    "comedy",
    "country",
    "dance",
    "death-metal",
    "deep-house",
    "detroit-techno",
    "disco",
    "dub",
    "dubstep",
    "edm",
    "electro",
    "electronic",
    "emo",
    "folk",
    "french",
    "funk",
    "garage",
    "german",
    "gospel",
    "goth",
    "grindcore",
    "groove",
    "grunge",
    "guitar",
    "hard-rock",
    "hardcore",
    "heavy-metal",
    "hip-hop",
    "honky-tonk",
    "house",
    "idm",
    "indian",
    "indie",
    "indie-pop",
    "industrial",
    "iranian",
    "j-dance",
    "j-pop",
    "j-rock",
    "jazz",
    "k-pop",
    "kids",
    "latin",
    "latino",
    "malay",
    "mandopop",
    "metal",
    "metalcore",
    "minimal-techno",
    "mpb",
    "new-age",
    "opera",
    "party",
    "piano",
    "pop",
    "pop-film",
    "power-pop",
    "progressive-house",
    "psych-rock",
    "punk",
    "punk-rock",
    "r-n-b",
    "reggae",
    "rock",
    "rock-n-roll",
    "rockabilly",
    "romance",
    "samba",
    "sertanejo",
    "singer-songwriter",
    "ska",
    "sleep",
    "songwriter",
    "soul",
    "spanish",
    "swedish",
    "synth-pop",
    "tango",
    "techno",
    "trance",
    "turkish",
    "world-music",
)

GENRE_SET = frozenset(GENRES)

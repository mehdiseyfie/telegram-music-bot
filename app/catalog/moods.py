"""The moods the bot offers, and how each is searched for.

Development Mode leaves only /search for finding tracks (no recommendations
or audio features), so a mood is a handful of search queries; tracks are
drawn from them in turn. The genre names are a best guess at Spotify's artist
genres and are worth tuning against live results.
"""

from __future__ import annotations

from enum import StrEnum


class Mood(StrEnum):
    HAPPY = "happy"
    SAD = "sad"
    ENERGETIC = "energetic"
    CALM = "calm"
    ROMANTIC = "romantic"
    ANGRY = "angry"


MOOD_QUERIES: dict[Mood, tuple[str, ...]] = {
    Mood.HAPPY: ('genre:"dance pop"', 'genre:"pop"', "happy"),
    Mood.SAD: ('genre:"acoustic pop"', 'genre:"singer-songwriter"', "sad"),
    Mood.ENERGETIC: ('genre:"edm"', 'genre:"electro house"', "energetic"),
    Mood.CALM: ('genre:"ambient"', 'genre:"new age"', "calm"),
    Mood.ROMANTIC: ('genre:"r&b"', 'genre:"soul"', "love songs"),
    Mood.ANGRY: ('genre:"metal"', 'genre:"hard rock"', 'genre:"punk"'),
}

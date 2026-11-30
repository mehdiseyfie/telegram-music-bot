"""Every button's callback data must fit Telegram's 64-byte limit.

`LARGEST` holds the longest realistic instance of every `CallbackData` class.
The coverage test fails when a new class appears without an entry here, so the
limit is checked for every button the bot can ever send.
"""

from __future__ import annotations

import pytest
from aiogram.filters.callback_data import CallbackData

import app.bot  # noqa: F401  imports every handlers module, and with them every CallbackData
from app.catalog.callbacks import GenrePageCB
from app.catalog.genres import GENRES
from app.catalog.moods import Mood
from app.catalog.sources import SourceType
from app.i18n import Language
from app.menu.callbacks import MenuAction, MenuCB
from app.playlists.callbacks import BuildCB, ChooseSizeCB
from app.subscription.callbacks import CheckMembershipCB
from app.users.callbacks import LanguageCB

TELEGRAM_CALLBACK_DATA_LIMIT = 64  # bytes

SPOTIFY_ID = "4Z8W4fKeB5YxbusRsdQVPb"  # ids are always 22 characters
LONGEST_GENRE = max(GENRES, key=len)
LONGEST_MOOD = max((mood.value for mood in Mood), key=len)

LARGEST: dict[type[CallbackData], list[CallbackData]] = {
    MenuCB: [MenuCB(action=action) for action in MenuAction],
    LanguageCB: [LanguageCB(language=language) for language in Language],
    GenrePageCB: [GenrePageCB(page=99)],
    CheckMembershipCB: [CheckMembershipCB()],
    ChooseSizeCB: [
        ChooseSizeCB(source=SourceType.ARTIST, value=SPOTIFY_ID),
        ChooseSizeCB(source=SourceType.GENRE, value=LONGEST_GENRE),
        ChooseSizeCB(source=SourceType.MOOD, value=LONGEST_MOOD),
    ],
    BuildCB: [
        BuildCB(source=SourceType.ARTIST, value=SPOTIFY_ID, count=100),
        BuildCB(source=SourceType.TRACK, value=SPOTIFY_ID, count=100),
        BuildCB(source=SourceType.GENRE, value=LONGEST_GENRE, count=100),
        BuildCB(source=SourceType.MOOD, value=LONGEST_MOOD, count=100),
    ],
}


def all_callback_data_classes() -> set[type[CallbackData]]:
    found: set[type[CallbackData]] = set()
    pending = list(CallbackData.__subclasses__())
    while pending:
        cls = pending.pop()
        if cls.__module__.startswith("app."):
            found.add(cls)
        pending.extend(cls.__subclasses__())
    return found


def test_every_callback_data_class_has_a_size_example() -> None:
    assert all_callback_data_classes() == set(LARGEST)


@pytest.mark.parametrize(
    "instance", [instance for instances in LARGEST.values() for instance in instances], ids=str
)
def test_packed_data_fits_and_round_trips(instance: CallbackData) -> None:
    packed = instance.pack()

    assert len(packed.encode("utf-8")) <= TELEGRAM_CALLBACK_DATA_LIMIT, packed
    assert type(instance).unpack(packed) == instance


@pytest.mark.parametrize(
    "cls, packed",
    [
        (MenuCB, "m:nope"),
        (MenuCB, "m:"),
        (LanguageCB, "lang:de"),
        (BuildCB, "pb:genre:rock:75"),
        (BuildCB, "pb:album:x:50"),
        (BuildCB, "pb:genre:ro ck:50"),
        (BuildCB, "pb:genre:rock:50:extra"),
        (ChooseSizeCB, "ps:genre:" + "x" * 41),
        (GenrePageCB, "gp:-1"),
        (GenrePageCB, "gp:100"),
    ],
)
def test_unknown_values_are_rejected(cls: type[CallbackData], packed: str) -> None:
    # aiogram's filter treats both as "this button is not mine".
    with pytest.raises((TypeError, ValueError)):
        cls.unpack(packed)

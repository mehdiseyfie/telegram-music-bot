"""Every button's callback data must fit Telegram's 64-byte limit.

`LARGEST` holds the longest realistic instance of every `CallbackData` class.
The coverage test fails when a new class appears without an entry here, so the
limit is checked for every button the bot can ever send.
"""

from __future__ import annotations

import pytest
from aiogram.filters.callback_data import CallbackData

import app.bot  # noqa: F401  imports every handlers module, and with them every CallbackData
from app.i18n import Language
from app.menu.callbacks import MenuAction, MenuCB
from app.users.callbacks import LanguageCB

TELEGRAM_CALLBACK_DATA_LIMIT = 64  # bytes

LARGEST: dict[type[CallbackData], list[CallbackData]] = {
    MenuCB: [MenuCB(action=action) for action in MenuAction],
    LanguageCB: [LanguageCB(language=language) for language in Language],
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


@pytest.mark.parametrize("packed", ["m:nope", "lang:de", "m:"])
def test_unknown_values_are_rejected(packed: str) -> None:
    cls = MenuCB if packed.startswith("m:") else LanguageCB

    with pytest.raises(ValueError):
        cls.unpack(packed)

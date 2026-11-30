from __future__ import annotations

import pytest

from app.i18n import Language, t
from app.menu.callbacks import MenuAction, MenuCB
from app.menu.views import main_menu
from app.users.callbacks import LanguageCB
from app.users.views import language_picker
from tests.helpers import button_data


@pytest.mark.parametrize("language", list(Language))
def test_main_menu_offers_every_section_in_the_users_language(language: Language) -> None:
    text, keyboard = main_menu(language)

    assert text == t("menu.title", language)
    assert button_data(keyboard) == [
        MenuCB(action=action).pack()
        for action in (
            MenuAction.SONGS,
            MenuAction.ARTISTS,
            MenuAction.MOODS,
            MenuAction.GENRES,
            MenuAction.LANGUAGE,
        )
    ]
    assert keyboard.inline_keyboard[0][0].text == t("menu.discover_songs", language)


def test_language_picker_offers_every_language_and_a_way_back() -> None:
    _, keyboard = language_picker(Language.FA)

    assert button_data(keyboard) == [
        LanguageCB(language=Language.EN).pack(),
        LanguageCB(language=Language.FA).pack(),
        MenuCB(action=MenuAction.HOME).pack(),
    ]
    assert keyboard.inline_keyboard[1][0].text == t("menu.back", Language.FA)

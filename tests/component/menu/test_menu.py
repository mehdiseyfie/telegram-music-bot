"""The main menu: real dispatcher, real database, updates in, Bot API calls out."""

from __future__ import annotations

import pytest
from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import AnswerCallbackQuery, EditMessageText, SendMessage

from app.i18n import Language, t
from app.menu.callbacks import MenuAction, MenuCB
from tests.fakes import RecordingSession, callback_update, make_user, message_update
from tests.helpers import button_data

HOME = MenuCB(action=MenuAction.HOME).pack()


@pytest.mark.parametrize("command", ["/start", "/menu"])
async def test_command_shows_the_main_menu(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession, command: str
) -> None:
    await dispatcher.feed_update(bot, message_update(command, user=make_user(user_id=77)))

    [reply] = telegram.sent(SendMessage)
    assert reply.chat_id == 77
    assert reply.text == t("menu.title", Language.EN)
    assert len(button_data(reply.reply_markup)) == 5


async def test_plain_text_gets_the_main_menu_instead_of_silence(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession
) -> None:
    await dispatcher.feed_update(bot, message_update("hello?"))

    [reply] = telegram.sent(SendMessage)
    assert reply.text == t("menu.title", Language.EN)


async def test_home_button_edits_the_message_in_place(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession
) -> None:
    await dispatcher.feed_update(bot, callback_update(HOME, message_id=500))

    [edit] = telegram.sent(EditMessageText)
    assert edit.message_id == 500
    assert edit.text == t("menu.title", Language.EN)
    assert telegram.sent(SendMessage) == []
    assert len(telegram.sent(AnswerCallbackQuery)) == 1  # the spinner stops, exactly once


async def test_a_message_too_old_to_edit_gets_a_new_one(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession
) -> None:
    user = make_user(user_id=88)
    await dispatcher.feed_update(bot, callback_update(HOME, user=user, accessible=False))

    assert telegram.sent(EditMessageText) == []
    [reply] = telegram.sent(SendMessage)
    assert reply.chat_id == 88


async def test_pressing_the_screen_already_shown_is_not_an_error(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession
) -> None:
    def not_modified(bot: Bot, method: EditMessageText) -> None:
        raise TelegramBadRequest(method=method, message="Bad Request: message is not modified")

    telegram.respond(EditMessageText, not_modified)

    await dispatcher.feed_update(bot, callback_update(HOME))

    assert telegram.sent(SendMessage) == []


async def test_a_failed_edit_falls_back_to_a_new_message(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession
) -> None:
    def cannot_edit(bot: Bot, method: EditMessageText) -> None:
        raise TelegramBadRequest(method=method, message="Bad Request: message can't be edited")

    telegram.respond(EditMessageText, cannot_edit)

    await dispatcher.feed_update(bot, callback_update(HOME))

    [reply] = telegram.sent(SendMessage)
    assert reply.text == t("menu.title", Language.EN)


@pytest.mark.parametrize(
    "action", [MenuAction.SONGS, MenuAction.ARTISTS, MenuAction.MOODS, MenuAction.GENRES]
)
async def test_sections_not_rebuilt_yet_say_so(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession, action: MenuAction
) -> None:
    user = make_user(language_code="fa")
    await dispatcher.feed_update(bot, callback_update(MenuCB(action=action).pack(), user=user))

    [answer] = telegram.sent(AnswerCallbackQuery)
    assert answer.text == t("menu.coming_soon", Language.FA)
    assert answer.show_alert is True
    assert telegram.sent(EditMessageText) == []


@pytest.mark.parametrize("legacy_data", ["song", "genre_rock", "100_genre_hip-hop", "lang_fa"])
async def test_buttons_left_by_the_legacy_bot_lead_back_to_the_menu(
    dispatcher: Dispatcher, bot: Bot, telegram: RecordingSession, legacy_data: str
) -> None:
    await dispatcher.feed_update(bot, callback_update(legacy_data))

    assert len(telegram.sent(AnswerCallbackQuery)) == 1
    [edit] = telegram.sent(EditMessageText)
    assert edit.text == t("menu.title", Language.EN)

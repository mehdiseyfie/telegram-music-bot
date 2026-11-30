"""A Bot API that records calls instead of making them, and update builders.

Component tests feed real `Update` objects through the real dispatcher
(`dispatcher.feed_update(bot, update)`) with a bot whose session is a
`RecordingSession`. Every Bot API call a handler makes is recorded, so a test
asserts on what the bot *sent* -- the bot's equivalent of the template's
"HTTP in, JSON out".
"""

from __future__ import annotations

import datetime
import itertools
from collections.abc import AsyncGenerator, Callable
from typing import Any

from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import EditMessageText, SendMessage, TelegramMethod
from aiogram.types import (
    CallbackQuery,
    Chat,
    InaccessibleMessage,
    InlineQuery,
    Message,
    MessageEntity,
    Update,
    User,
)

TEST_BOT_TOKEN = "42:TEST-TOKEN"


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


class RecordingSession(BaseSession):
    def __init__(self) -> None:
        super().__init__()
        self.requests: list[TelegramMethod[Any]] = []
        self._results: dict[type[TelegramMethod[Any]], Callable[[Bot, Any], Any]] = {}
        self._message_ids = itertools.count(1000)

    def respond(
        self, method_type: type[TelegramMethod[Any]], result: Callable[[Bot, Any], Any]
    ) -> None:
        """Answer every `method_type` call with `result(bot, method)`."""
        self._results[method_type] = result

    def sent(self, method_type: type[TelegramMethod[Any]]) -> list[Any]:
        """The recorded calls of one type, oldest first."""
        return [request for request in self.requests if isinstance(request, method_type)]

    async def make_request(
        self, bot: Bot, method: TelegramMethod[Any], timeout: int | None = None
    ) -> Any:
        self.requests.append(method)
        result = self._results.get(type(method))
        if result is not None:
            return result(bot, method)
        return self._default_result(bot, method)

    def _default_result(self, bot: Bot, method: TelegramMethod[Any]) -> Any:
        if isinstance(method, SendMessage):
            return Message.model_validate(
                {
                    "message_id": next(self._message_ids),
                    "date": _now(),
                    "chat": {"id": method.chat_id, "type": "private"},
                    "text": method.text,
                },
                context={"bot": bot},
            )
        if method.__returning__ is bool or isinstance(method, EditMessageText):
            # EditMessageText returns `Message | bool`; no handler reads it.
            return True
        raise AssertionError(
            f"RecordingSession has no result for {type(method).__name__}; "
            "register one with session.respond(...)"
        )

    async def stream_content(
        self,
        url: str,
        headers: dict[str, Any] | None = None,
        timeout: int = 30,
        chunk_size: int = 65536,
        raise_for_status: bool = True,
    ) -> AsyncGenerator[bytes, None]:
        raise AssertionError("tests do not download files")
        yield b""  # pragma: no cover - makes this an async generator

    async def close(self) -> None:
        return None


def make_user(
    *, user_id: int = 1001, username: str | None = "alice", language_code: str | None = "en"
) -> User:
    return User(
        id=user_id,
        is_bot=False,
        first_name="Test",
        username=username,
        language_code=language_code,
    )


def message_update(
    text: str,
    *,
    user: User | None = None,
    update_id: int = 1,
) -> Update:
    """A private-chat text message, with a `bot_command` entity when it is one."""
    user = user or make_user()
    entities = None
    if text.startswith("/"):
        entities = [MessageEntity(type="bot_command", offset=0, length=len(text.split()[0]))]
    return Update(
        update_id=update_id,
        message=Message(
            message_id=update_id,
            date=_now(),
            chat=Chat(id=user.id, type="private"),
            from_user=user,
            text=text,
            entities=entities,
        ),
    )


def callback_update(
    data: str,
    *,
    user: User | None = None,
    update_id: int = 1,
    message_id: int = 500,
    accessible: bool = True,
) -> Update:
    """A button press on a message the bot sent earlier.

    `accessible=False` models a message older than 48 hours, which Telegram
    delivers as `InaccessibleMessage` and no longer lets the bot edit.
    """
    user = user or make_user()
    chat = Chat(id=user.id, type="private")
    message: Message | InaccessibleMessage
    if accessible:
        message = Message(message_id=message_id, date=_now(), chat=chat, text="(earlier message)")
    else:
        message = InaccessibleMessage(chat=chat, message_id=message_id)
    return Update(
        update_id=update_id,
        callback_query=CallbackQuery(
            id=f"cbq-{update_id}",
            from_user=user,
            chat_instance="test-chat",
            message=message,
            data=data,
        ),
    )


def inline_update(query: str, *, user: User | None = None, update_id: int = 1) -> Update:
    """Someone typing `@bot <query>` in any chat."""
    return Update(
        update_id=update_id,
        inline_query=InlineQuery(
            id=f"iq-{update_id}", from_user=user or make_user(), query=query, offset=""
        ),
    )

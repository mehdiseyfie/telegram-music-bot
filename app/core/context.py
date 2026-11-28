"""Per-update context for log records.

The `context` middleware (Phase 2) sets these at the start of every update;
`ContextFilter` stamps them on every log record emitted while that update is
being handled, so one grep finds everything a single update caused.

Telegram ids, not usernames: the log is for correlating events, and a username
is personal data that then has to be managed wherever the logs end up.
"""

from __future__ import annotations

import logging
from contextvars import ContextVar

update_id: ContextVar[int | None] = ContextVar("update_id", default=None)
telegram_id: ContextVar[int | None] = ContextVar("telegram_id", default=None)


class ContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.update_id = update_id.get()
        record.telegram_id = telegram_id.get()
        return True

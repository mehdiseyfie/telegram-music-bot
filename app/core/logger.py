"""Logging, configured in one declarative pass.

`dictConfig` rather than hand-walking the logger tree: it is applied atomically,
it re-points the loggers that aiogram and sqlalchemy create for themselves at
our handler in the same breath, and the whole configuration reads as data.

`LOG_FORMAT=console` is for a terminal. `LOG_FORMAT=json` writes one object per
line, which is what a log shipper wants; anything a filter attaches to a record
(`update_id`, `telegram_id`) rides along as a field.
"""

from __future__ import annotations

import json
import logging
from logging.config import dictConfig
from typing import Any

from app.core.config import LogFormat, settings

# Everything logging puts on a record itself. What is left over was attached by
# one of our filters and belongs in the JSON output.
_BUILTIN_RECORD_KEYS = frozenset(vars(logging.LogRecord("", 0, "", 0, "", None, None))) | {
    "message",
    "asctime",
    "taskName",
}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": self.formatTime(record),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        payload.update({
            key: value for key, value in vars(record).items() if key not in _BUILTIN_RECORD_KEYS
        })
        return json.dumps(payload, default=str)


def build_config() -> dict[str, Any]:
    formatter = "json" if settings.LOG_FORMAT == LogFormat.JSON else "console"

    return {
        "version": 1,
        # Loggers already created by imported libraries keep working; this only
        # replaces their handlers, it does not silence them.
        "disable_existing_loggers": False,
        "filters": {
            "context": {"()": "app.core.context.ContextFilter"},
        },
        "formatters": {
            "console": {
                "format": "%(asctime)s %(levelname)-8s %(name)s: %(message)s",
                "datefmt": "%H:%M:%S",
            },
            "json": {"()": "app.core.logger.JsonFormatter"},
        },
        "handlers": {
            "default": {
                "class": "logging.StreamHandler",
                "stream": "ext://sys.stdout",
                "formatter": formatter,
                "filters": ["context"],
            },
        },
        "root": {"handlers": ["default"], "level": settings.LOG_LEVEL},
        "loggers": {
            # Noisy at INFO and says nothing the root logger does not.
            "sqlalchemy.engine": {"level": "WARNING"},
        },
    }


def initialize_logging() -> None:
    dictConfig(build_config())

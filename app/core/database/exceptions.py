"""Reading a postgres integrity error precisely enough to act on it.

SQLAlchemy wraps every driver error in `IntegrityError`, so "that name is taken"
and "that foreign key does not exist" arrive at the call site looking identical.
Underneath is an asyncpg exception that names both the SQLSTATE and the exact
constraint the database rejected, which is what these helpers surface.

Matching on the constraint *name* rather than on words in the error message
matters: the message is prose, it is not part of postgres' contract, and a
substring check against it silently starts passing -- or failing -- when the
wording, the locale, or a column name changes.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.exc import IntegrityError

# https://www.postgresql.org/docs/current/errcodes-appendix.html
UNIQUE_VIOLATION = "23505"
FOREIGN_KEY_VIOLATION = "23503"
NOT_NULL_VIOLATION = "23502"
CHECK_VIOLATION = "23514"


class DatabaseUnavailableError(Exception):
    """Raised when the application cannot reach the database at startup."""


@dataclass(frozen=True)
class ConstraintViolation:
    """What the database actually objected to."""

    sqlstate: str
    constraint: str | None
    table: str | None


def read_violation(error: IntegrityError) -> ConstraintViolation | None:
    """Unwrap an `IntegrityError` into the driver's own account of it.

    Returns None when the error did not come from postgres, which is the case
    for a driver mismatch or a hand-rolled exception in a test.
    """
    cause = getattr(getattr(error, "orig", None), "__cause__", None)
    sqlstate = getattr(cause, "sqlstate", None)
    if sqlstate is None:
        return None

    return ConstraintViolation(
        sqlstate=sqlstate,
        constraint=getattr(cause, "constraint_name", None),
        table=getattr(cause, "table_name", None),
    )


def violates(error: IntegrityError, constraint: str, *, sqlstate: str) -> bool:
    return (violation := read_violation(error)) is not None and (
        violation.sqlstate == sqlstate and violation.constraint == constraint
    )


def violates_unique(error: IntegrityError, constraint: str) -> bool:
    """True when `error` is this exact unique constraint being broken.

    except IntegrityError as exc:
        if violates_unique(exc, NAME_IS_UNIQUE):
            raise AppError(...) from exc
        raise
    """
    return violates(error, constraint, sqlstate=UNIQUE_VIOLATION)


def violates_foreign_key(error: IntegrityError, constraint: str) -> bool:
    """True when `error` is this exact foreign key being broken."""
    return violates(error, constraint, sqlstate=FOREIGN_KEY_VIOLATION)

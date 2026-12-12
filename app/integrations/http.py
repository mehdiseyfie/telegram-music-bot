"""GET-and-parse for the keyless JSON APIs, with the retry policy they share.

- Network errors, timeouts and 5xx: retried with backoff, then the provider's
  `unavailable` error.
- 429: one short `Retry-After` is waited out, then `unavailable`.
- 404: `not_found`; any other 4xx: `error`.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

import httpx

from .errors import IntegrationError, IntegrationNotFound, IntegrationUnavailable

logger = logging.getLogger(__name__)

# Generous: the bot's network can route through a slow VPN.
DEFAULT_TIMEOUT = httpx.Timeout(20.0, connect=10.0)
RETRY_DELAYS = (0.5, 1.5)  # seconds before the 2nd and 3rd attempt
MAX_INLINE_RETRY_AFTER = 5


class RequestPacer:
    """At most `rate` requests per `per` seconds through one client, process-wide.

    Some providers block an IP outright when it goes over their limit (Deezer:
    about 50 requests per 5 s, then "Access Denied" for a while), so staying
    under it is cheaper than handling the error. Waiters go in arrival order.
    """

    def __init__(
        self,
        *,
        rate: int,
        per: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._rate = rate
        self._per = per
        self._clock = clock
        self._sleep = sleep
        self._sent: deque[float] = deque()
        self._lock = asyncio.Lock()

    async def wait(self) -> None:
        async with self._lock:
            now = self._clock()
            while self._sent and self._sent[0] <= now - self._per:
                self._sent.popleft()
            if len(self._sent) >= self._rate:
                await self._sleep(self._sent[0] + self._per - now)
                self._sent.popleft()
            self._sent.append(self._clock())


@dataclass(frozen=True, slots=True)
class ErrorTypes:
    error: type[IntegrationError]
    unavailable: type[IntegrationUnavailable]
    not_found: type[IntegrationNotFound]


async def get_json(
    http: httpx.AsyncClient,
    path: str,
    *,
    params: Mapping[str, str | int] | None = None,
    errors: ErrorTypes,
    sleep: Callable[[float], Awaitable[None]],
    pacer: RequestPacer | None = None,
) -> Any:
    failed_attempts = 0
    waited_for_rate_limit = False
    while True:
        if pacer is not None:
            await pacer.wait()
        try:
            response = await http.get(path, params=params)
        except httpx.TransportError as exc:
            if failed_attempts < len(RETRY_DELAYS):
                await sleep(RETRY_DELAYS[failed_attempts])
                failed_attempts += 1
                continue
            raise errors.unavailable(f"GET {path}: {exc!r}") from exc

        status = response.status_code
        if status == 429:
            retry_after = _retry_after(response)
            if not waited_for_rate_limit and retry_after <= MAX_INLINE_RETRY_AFTER:
                waited_for_rate_limit = True
                await sleep(retry_after)
                continue
            raise errors.unavailable(f"GET {path}: rate limited", status=429)
        if status >= 500:
            if failed_attempts < len(RETRY_DELAYS):
                await sleep(RETRY_DELAYS[failed_attempts])
                failed_attempts += 1
                continue
            raise errors.unavailable(f"GET {path} failed", status=status)
        if status == 404:
            raise errors.not_found(f"GET {path}: not found", status=404)
        if status >= 400:
            raise errors.error(f"GET {path}: HTTP {status}", status=status)
        try:
            return response.json()
        except ValueError as exc:
            raise errors.error(f"GET {path}: response is not JSON", status=status) from exc


def _retry_after(response: httpx.Response) -> int:
    try:
        return max(1, int(response.headers.get("Retry-After", "1")))
    except ValueError:
        return 1

"""Background work that must not hold up the update that asked for it.

A playlist build takes ten or more Spotify searches. The handler records the
request, answers "building..." and submits the build here; the user's next
tap is handled while it runs.

In-process on purpose (decision D4 in docs/MIGRATION_PLAN.md): one bot process is
enough, and a job here is just a coroutine. Job functions take everything they
need as keyword arguments -- ids, not ORM objects or updates -- so moving to a
queue (arq, taskiq) later changes this runner, not the jobs.

What this runner guarantees:
- at most `concurrency` jobs run at once; the rest wait their turn;
- a task is referenced until it finishes, so it cannot be garbage-collected
  mid-run (asyncio only keeps weak references to tasks);
- a failing job is logged with its traceback and does not affect any other;
- `shutdown` lets running jobs finish for a while, then cancels the rest.
  Builds cut off this way are failed by the stuck-build sweep at the next start.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

logger = logging.getLogger(__name__)

Job = Callable[[], Awaitable[None]]


class JobRunner:
    def __init__(self, *, concurrency: int) -> None:
        self._slots = asyncio.Semaphore(concurrency)
        self._tasks: set[asyncio.Task[None]] = set()
        self._closed = False

    @property
    def running(self) -> int:
        return len(self._tasks)

    def submit(self, name: str, job: Job) -> asyncio.Task[None]:
        """Start `job` in the background. The task inherits the caller's context,
        so its log lines still carry the update and user ids."""
        if self._closed:
            raise RuntimeError("the job runner is shut down")
        task = asyncio.create_task(self._run(name, job), name=name)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def wait_idle(self) -> None:
        """Wait until every submitted job has finished (tests, and shutdown)."""
        while self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)

    async def shutdown(self, *, timeout: float) -> None:
        self._closed = True
        if not self._tasks:
            return
        logger.info("waiting up to %ss for %s background job(s)", timeout, len(self._tasks))
        _, pending = await asyncio.wait(set(self._tasks), timeout=timeout)
        for task in pending:
            task.cancel()
        if pending:
            logger.warning("cancelled %s background job(s) at shutdown", len(pending))
            await asyncio.gather(*pending, return_exceptions=True)

    async def _run(self, name: str, job: Job) -> None:
        async with self._slots:
            try:
                await job()
            except asyncio.CancelledError:
                logger.warning("job %s was cancelled", name)
                raise
            except Exception:
                logger.exception("job %s failed", name)

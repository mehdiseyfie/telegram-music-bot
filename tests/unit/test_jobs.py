from __future__ import annotations

import asyncio
import logging
from contextvars import ContextVar

import pytest

from app.core.jobs import JobRunner


async def test_jobs_run_in_the_background() -> None:
    runner = JobRunner(concurrency=2)
    done: list[int] = []

    async def job() -> None:
        done.append(1)

    runner.submit("one", job)
    assert done == []  # submit does not wait
    await runner.wait_idle()

    assert done == [1]
    assert runner.running == 0


async def test_no_more_than_concurrency_jobs_run_at_once() -> None:
    runner = JobRunner(concurrency=2)
    running = 0
    peak = 0
    release = asyncio.Event()

    async def job() -> None:
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await release.wait()
        running -= 1

    for n in range(5):
        runner.submit(f"job-{n}", job)
    await asyncio.sleep(0)
    release.set()
    await runner.wait_idle()

    assert peak == 2


async def test_a_failing_job_is_logged_and_does_not_affect_others(
    caplog: pytest.LogCaptureFixture,
) -> None:
    runner = JobRunner(concurrency=2)
    done: list[str] = []

    async def bad() -> None:
        raise RuntimeError("boom")

    async def good() -> None:
        done.append("good")

    with caplog.at_level(logging.ERROR, logger="app.core.jobs"):
        runner.submit("bad", bad)
        runner.submit("good", good)
        await runner.wait_idle()

    assert done == ["good"]
    [record] = caplog.records
    assert "bad" in record.getMessage() and record.exc_info


async def test_jobs_keep_the_submitters_context() -> None:
    """So a build's log lines still carry the update and user that asked for it."""
    marker: ContextVar[str] = ContextVar("marker", default="none")
    seen: list[str] = []
    runner = JobRunner(concurrency=1)

    async def job() -> None:
        seen.append(marker.get())

    marker.set("update-7")
    runner.submit("job", job)
    await runner.wait_idle()

    assert seen == ["update-7"]


async def test_shutdown_waits_then_cancels_and_refuses_new_jobs() -> None:
    runner = JobRunner(concurrency=2)
    finished: list[str] = []
    cancelled: list[str] = []

    async def quick() -> None:
        await asyncio.sleep(0)
        finished.append("quick")

    async def stuck() -> None:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.append("stuck")
            raise

    runner.submit("quick", quick)
    runner.submit("stuck", stuck)
    await runner.shutdown(timeout=0.05)

    assert finished == ["quick"]
    assert cancelled == ["stuck"]
    with pytest.raises(RuntimeError):
        runner.submit("late", quick)

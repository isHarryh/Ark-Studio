# Copyright (c) 2024-2026, Harry Huang
# @ BSD 3-Clause License
"""Tests for JobManager mutual exclusion, ETA, warning isolation, failure, and cancellation."""

import asyncio
from typing import Any

import pytest
from uniloom_core.errors import ErrorCode, UniLoomError
from uniloom_core.models import JobEventKind, JobStatus
from uniloom_core.pipeline.jobs import JobContext, JobManager


async def test_job_conflict_warning_isolation_and_event_stream() -> None:
    manager = JobManager()
    progress_ready = asyncio.Event()
    gate = asyncio.Event()

    async def slow_runner(ctx: JobContext) -> dict[str, Any]:
        ctx.update_progress(0, 2, message="Step 0")
        await asyncio.sleep(0.01)
        ctx.update_progress(1, 2, message="Step 1")
        ctx.warn("Minor warning")
        progress_ready.set()
        await gate.wait()
        ctx.update_progress(2, 2, message="All done")
        return {"ok": True}

    job = await manager.submit(title="Slow scan", runner=slow_runner, exclusive_keys={"ws:1:scan"})

    with pytest.raises(UniLoomError) as exc_info:
        await manager.submit(title="Duplicate", runner=slow_runner, exclusive_keys={"ws:1:scan"})
    assert exc_info.value.code == ErrorCode.JOB_CONFLICT

    collected_kinds: list[JobEventKind] = []

    async def consume() -> None:
        async for event in manager.subscribe(job.id):
            collected_kinds.append(event.kind)

    consumer_task = asyncio.create_task(consume())
    await asyncio.wait_for(progress_ready.wait(), timeout=2.0)

    running = manager.get_job(job.id)
    assert running.status == JobStatus.RUNNING
    assert running.message == "Step 1"
    assert running.eta_seconds is not None
    assert running.eta_seconds > 0
    assert manager.cleanup_completed() == 0

    gate.set()
    final_info = await manager.wait_for_job(job.id)
    await consumer_task

    assert final_info.status == JobStatus.COMPLETED
    assert final_info.message == "All done"
    assert final_info.eta_seconds is None
    assert final_info.result == {"ok": True}
    assert {JobEventKind.STARTED, JobEventKind.PROGRESS, JobEventKind.WARNING, JobEventKind.COMPLETED}.issubset(
        collected_kinds
    )

    replayed = [ev.kind async for ev in manager.subscribe(job.id)]
    assert replayed[-1] == JobEventKind.COMPLETED
    assert manager.cleanup_completed() == 1


async def test_failed_and_cancelled_jobs() -> None:
    manager = JobManager()

    async def failing(ctx: JobContext) -> dict[str, Any]:
        ctx.update_progress(0, 2)
        await asyncio.sleep(0.01)
        ctx.update_progress(1, 2)
        raise UniLoomError(ErrorCode.MOUNT_INVALID_PATH, "Mount vanished")

    f_job = await manager.submit(title="Fail", runner=failing)
    f_info = await manager.wait_for_job(f_job.id)
    assert f_info.status == JobStatus.FAILED
    assert f_info.error_code == ErrorCode.MOUNT_INVALID_PATH
    assert f_info.eta_seconds is None

    started = asyncio.Event()

    async def forever(_: JobContext) -> dict[str, Any]:
        started.set()
        await asyncio.sleep(60)
        return {}

    c_job = await manager.submit(title="Forever", runner=forever, exclusive_keys={"ws:cancel"})
    await asyncio.wait_for(started.wait(), timeout=2.0)
    await manager.shutdown()

    c_info = await manager.wait_for_job(c_job.id)
    assert c_info.status == JobStatus.CANCELLED
    assert [ev.kind async for ev in manager.subscribe(c_job.id)][-1] == JobEventKind.CANCELLED
    assert manager.cleanup_completed() == 2

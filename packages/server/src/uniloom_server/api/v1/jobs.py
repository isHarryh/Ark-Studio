# Copyright (c) 2024-2026, Harry Huang
# @ BSD 3-Clause License
"""Thin HTTP and SSE routes for asynchronous job status and event streaming."""

from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import aclosing
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel
from uniloom_core.models import JobEvent, JobInfo

from uniloom_server.deps import AppCtxDep

router = APIRouter(prefix="/jobs", tags=["jobs"])


class CleanupJobsResponse(BaseModel):
    """Response envelope reporting how many finished jobs were removed."""

    removed: int


@router.get("")
async def list_jobs(ctx: AppCtxDep) -> list[JobInfo]:
    """Lists all registered jobs and their current status."""
    return ctx.jobs.list_jobs()


@router.post("/cleanup")
async def cleanup_jobs(ctx: AppCtxDep) -> CleanupJobsResponse:
    """Removes completed, failed, and cancelled jobs from the in-memory registry."""
    return CleanupJobsResponse(removed=ctx.jobs.cleanup_completed())


@router.get("/{job_id}")
async def get_job(job_id: str, ctx: AppCtxDep) -> JobInfo:
    """Gets current status details for a single job."""
    return ctx.jobs.get_job(job_id)


async def _subscribe_job_events(
    job_id: str,
    ctx: AppCtxDep,
) -> AsyncIterator[AsyncGenerator[JobEvent, None]]:
    """Subscribes to job events eagerly so missing jobs fail before streaming starts."""
    events = ctx.jobs.subscribe(job_id)
    async with aclosing(events):
        yield events


@router.get("/{job_id}/events", response_class=EventSourceResponse)
async def stream_job_events(
    events: Annotated[AsyncGenerator[JobEvent, None], Depends(_subscribe_job_events)],
) -> AsyncIterator[ServerSentEvent]:
    """Streams structured `JobEvent` notifications for a job using Server-Sent Events."""
    async for event in events:
        yield ServerSentEvent(data=event, event=event.kind.value)

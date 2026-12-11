# Copyright (c) 2024-2026, Harry Huang
# @ BSD 3-Clause License
"""Protocol-agnostic asynchronous job manager with progress tracking and event streaming."""

from __future__ import annotations

import asyncio
import time
from collections import deque
from collections.abc import AsyncGenerator, Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from loguru import logger

from uniloom_core.errors import ErrorCode, UniLoomError
from uniloom_core.models.jobs import JobEvent, JobEventKind, JobInfo, JobStatus

JobRunner = Callable[["JobContext"], Awaitable[dict[str, Any] | None]]

_MAX_PROGRESS_SAMPLES = 10
_TERMINAL_STATUSES = frozenset({JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED})


class _ManagedJob:
    def __init__(self, job_id: str, title: str, exclusive_keys: set[str]) -> None:
        self.id = job_id
        self.title = title
        self.exclusive_keys = set(exclusive_keys)
        self.status = JobStatus.PENDING
        self.message = ""
        self.done: float | None = None
        self.total: float | None = None
        self.error: str | None = None
        self.error_code: ErrorCode | None = None
        self.result: dict[str, Any] = {}
        self.created_at = datetime.now(UTC)
        self.started_at: datetime | None = None
        self.finished_at: datetime | None = None

        self._samples: deque[tuple[float, float]] = deque(maxlen=_MAX_PROGRESS_SAMPLES)
        self._history: list[JobEvent] = []
        self._subscribers: set[asyncio.Queue[JobEvent | None]] = set()
        self._task: asyncio.Task[None] | None = None

    @property
    def is_finished(self) -> bool:
        return self.status in _TERMINAL_STATUSES

    @property
    def progress_percent(self) -> float | None:
        if self.done is None or self.total is None:
            return None
        if self.total <= 0:
            return 0.0
        return max(0.0, min(1.0, self.done / self.total))

    def compute_eta(self) -> float | None:
        if self.status != JobStatus.RUNNING or len(self._samples) < 2:
            return None
        current = self.progress_percent
        if current is None or current >= 1.0:
            return None

        oldest_t, oldest_p = self._samples[0]
        newest_t, newest_p = self._samples[-1]
        elapsed = newest_t - oldest_t
        delta = newest_p - oldest_p
        if elapsed <= 0 or delta <= 0:
            return None

        eta = (1.0 - current) / (delta / elapsed)
        return eta if eta > 0 else None

    def record_progress(self, done: float, total: float) -> None:
        if self.is_finished:
            return
        self.done = done
        self.total = total
        percent = self.progress_percent
        if percent is not None:
            self._samples.append((time.monotonic(), percent))

    def emit(
        self,
        kind: JobEventKind,
        *,
        message: str | None = None,
        error_code: ErrorCode | None = None,
        data: dict[str, Any] | None = None,
        allow_when_finished: bool = False,
    ) -> JobEvent | None:
        if self.is_finished and not allow_when_finished:
            return None

        if message is not None and kind != JobEventKind.WARNING:
            self.message = message

        event = JobEvent(
            job_id=self.id,
            kind=kind,
            message=message if message is not None else self.message,
            done=self.done,
            total=self.total,
            progress_percent=self.progress_percent,
            eta_seconds=self.compute_eta(),
            error_code=error_code or self.error_code,
            data=data or {},
            timestamp=datetime.now(UTC),
        )
        self._history.append(event)
        for queue in list(self._subscribers):
            queue.put_nowait(event)
        return event

    def close_subscribers(self) -> None:
        for queue in list(self._subscribers):
            queue.put_nowait(None)

    def to_info(self) -> JobInfo:
        return JobInfo(
            id=self.id,
            title=self.title,
            status=self.status,
            message=self.message,
            done=self.done,
            total=self.total,
            progress_percent=self.progress_percent,
            eta_seconds=self.compute_eta(),
            error=self.error,
            error_code=self.error_code,
            result=dict(self.result),
            created_at=self.created_at,
            started_at=self.started_at,
            finished_at=self.finished_at,
        )


class JobContext:
    """Controlled progress reporting handle passed into job runner coroutines."""

    def __init__(self, job: _ManagedJob) -> None:
        self._job = job

    @property
    def job_id(self) -> str:
        """Returns the current job identifier."""
        return self._job.id

    def update_progress(self, done: float, total: float, *, message: str | None = None) -> None:
        """Updates job progress counters and broadcasts a `progress` event."""
        self._job.record_progress(done, total)
        self._job.emit(JobEventKind.PROGRESS, message=message)

    def update_message(self, message: str) -> None:
        """Updates the status message and broadcasts a `progress` event."""
        self._job.emit(JobEventKind.PROGRESS, message=message)

    def warn(self, message: str, *, data: dict[str, Any] | None = None) -> None:
        """Emits a non-fatal `warning` event without overwriting the job status message."""
        logger.warning("Job '{}': {}", self._job.id, message)
        self._job.emit(JobEventKind.WARNING, message=message, data=data)


class JobManager:
    """Coordinates background jobs with mutual exclusion and protocol-agnostic event streams."""

    def __init__(self) -> None:
        self._jobs: dict[str, _ManagedJob] = {}
        self._counter = 0

    def _require_job(self, job_id: str) -> _ManagedJob:
        job = self._jobs.get(job_id)
        if job is None:
            raise UniLoomError(ErrorCode.JOB_NOT_FOUND, f"Job not found: {job_id}", details={"job_id": job_id})
        return job

    def has_active_jobs_with_key_prefix(self, prefix: str) -> bool:
        """Returns True if any unfinished job holds an exclusive key starting with `prefix`."""
        return any(
            not job.is_finished and any(key.startswith(prefix) for key in job.exclusive_keys)
            for job in self._jobs.values()
        )

    async def submit(
        self,
        *,
        title: str,
        runner: JobRunner,
        exclusive_keys: set[str] | None = None,
    ) -> JobInfo:
        """Registers and starts a background job, raising `JOB_CONFLICT` on overlapping exclusive keys."""
        keys = set(exclusive_keys or set())

        if keys:
            for existing in self._jobs.values():
                if not existing.is_finished and (existing.exclusive_keys & keys):
                    raise UniLoomError(
                        ErrorCode.JOB_CONFLICT,
                        f"Job conflicts with active job '{existing.title}' ({existing.id})",
                        details={
                            "conflicting_job_id": existing.id,
                            "exclusive_keys": sorted(existing.exclusive_keys & keys),
                        },
                    )

        self._counter += 1
        job_id = f"job_{self._counter}"
        job = _ManagedJob(job_id=job_id, title=title, exclusive_keys=keys)
        self._jobs[job_id] = job
        job._task = asyncio.create_task(self._execute(job, runner), name=f"uniloom-{job_id}")
        logger.info("Submitted job '{}' ({})", job_id, title)
        return job.to_info()

    async def _execute(self, job: _ManagedJob, runner: JobRunner) -> None:
        job.status = JobStatus.RUNNING
        job.started_at = datetime.now(UTC)
        job.emit(JobEventKind.STARTED, message="Job started")
        ctx = JobContext(job)

        try:
            result = await runner(ctx)
            job.result = result or {}
            job.status = JobStatus.COMPLETED
            job.finished_at = datetime.now(UTC)
            job.emit(
                JobEventKind.COMPLETED,
                message=job.message or "Job completed",
                data=job.result,
                allow_when_finished=True,
            )
            logger.info("Job '{}' completed", job.id)
        except asyncio.CancelledError:
            job.status = JobStatus.CANCELLED
            job.finished_at = datetime.now(UTC)
            job.emit(JobEventKind.CANCELLED, message="Job cancelled", allow_when_finished=True)
            logger.info("Job '{}' cancelled", job.id)
            raise
        except UniLoomError as exc:
            job.status = JobStatus.FAILED
            job.finished_at = datetime.now(UTC)
            job.error = exc.message
            job.error_code = exc.code
            job.emit(
                JobEventKind.FAILED,
                message=exc.message,
                error_code=exc.code,
                data=exc.details,
                allow_when_finished=True,
            )
            logger.error("Job '{}' failed ({}): {}", job.id, exc.code.value, exc.message)
        except Exception as exc:
            job.status = JobStatus.FAILED
            job.finished_at = datetime.now(UTC)
            job.error = str(exc)
            job.error_code = ErrorCode.INTERNAL_ERROR
            job.emit(
                JobEventKind.FAILED,
                message=str(exc),
                error_code=ErrorCode.INTERNAL_ERROR,
                allow_when_finished=True,
            )
            logger.opt(exception=exc).error("Job '{}' failed unexpectedly", job.id)
        finally:
            job.close_subscribers()

    def get_job(self, job_id: str) -> JobInfo:
        """Returns the current `JobInfo` for a job ID or raises `JOB_NOT_FOUND`."""
        return self._require_job(job_id).to_info()

    def list_jobs(self) -> list[JobInfo]:
        """Returns snapshots for all registered jobs."""
        return [job.to_info() for job in self._jobs.values()]

    async def wait_for_job(self, job_id: str) -> JobInfo:
        """Awaits completion of a registered job and returns its final `JobInfo`."""
        job = self._require_job(job_id)
        if job._task is not None:
            try:
                await job._task
            except asyncio.CancelledError:
                if not job._task.cancelled():
                    raise
        return job.to_info()

    def cleanup_completed(self) -> int:
        """Removes finished jobs from the in-memory registry and returns the removed count."""
        finished_ids = [job_id for job_id, job in self._jobs.items() if job.is_finished]
        for job_id in finished_ids:
            del self._jobs[job_id]
        logger.info("Cleaned up {} finished jobs", len(finished_ids))
        return len(finished_ids)

    def subscribe(self, job_id: str) -> AsyncGenerator[JobEvent, None]:
        """Validates `job_id` eagerly and returns an async generator over historical and live events."""
        job = self._require_job(job_id)

        async def _stream() -> AsyncGenerator[JobEvent, None]:
            queue: asyncio.Queue[JobEvent | None] = asyncio.Queue()
            is_finished = job.is_finished
            history = list(job._history)

            if not is_finished:
                job._subscribers.add(queue)

            try:
                for event in history:
                    yield event

                if is_finished:
                    return

                while True:
                    item = await queue.get()
                    if item is None:
                        break
                    yield item
            finally:
                job._subscribers.discard(queue)

        return _stream()

    async def shutdown(self) -> None:
        """Cancels active background tasks and marks cancelled pending jobs as terminal."""
        active_jobs = [job for job in self._jobs.values() if job._task is not None and not job._task.done()]
        for job in active_jobs:
            assert job._task is not None
            job._task.cancel()
        if active_jobs:
            await asyncio.gather(*(job._task for job in active_jobs if job._task is not None), return_exceptions=True)

        for job in active_jobs:
            if not job.is_finished:
                job.status = JobStatus.CANCELLED
                job.finished_at = datetime.now(UTC)
                job.emit(JobEventKind.CANCELLED, message="Job cancelled", allow_when_finished=True)
                job.close_subscribers()

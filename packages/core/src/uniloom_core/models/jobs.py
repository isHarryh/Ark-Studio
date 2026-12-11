# Copyright (c) 2024-2026, Harry Huang
# @ BSD 3-Clause License
"""Pydantic v2 models for protocol-agnostic asynchronous job tracking and events."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from uniloom_core.errors import ErrorCode


class JobStatus(StrEnum):
    """Lifecycle status of an asynchronous job."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class JobEventKind(StrEnum):
    """Structured event kinds emitted during job execution."""

    STARTED = "started"
    PROGRESS = "progress"
    WARNING = "warning"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class JobEvent(BaseModel):
    """Protocol-agnostic progress or lifecycle event for a job."""

    job_id: str
    kind: JobEventKind
    message: str = ""
    done: float | None = None
    total: float | None = None
    progress_percent: float | None = None
    eta_seconds: float | None = None
    error_code: ErrorCode | None = None
    data: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime


class JobInfo(BaseModel):
    """Current snapshot of a registered job's state."""

    id: str
    title: str
    status: JobStatus
    message: str = ""
    done: float | None = None
    total: float | None = None
    progress_percent: float | None = None
    eta_seconds: float | None = None
    error: str | None = None
    error_code: ErrorCode | None = None
    result: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None

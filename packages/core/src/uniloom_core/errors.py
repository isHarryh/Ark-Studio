# Copyright (c) 2024-2026, Harry Huang
# @ BSD 3-Clause License
"""Structured error codes and exception definitions for UniLoom."""

from enum import StrEnum
from typing import Any


class ErrorCode(StrEnum):
    """Machine-readable error codes shared across core, API, and future adapters."""

    WORKSPACE_NOT_FOUND = "WORKSPACE_NOT_FOUND"
    WORKSPACE_INVALID_PATH = "WORKSPACE_INVALID_PATH"
    WORKSPACE_ALREADY_OPEN = "WORKSPACE_ALREADY_OPEN"
    MOUNT_NOT_FOUND = "MOUNT_NOT_FOUND"
    MOUNT_INVALID_PATH = "MOUNT_INVALID_PATH"
    MOUNT_DUPLICATE = "MOUNT_DUPLICATE"
    SNAPSHOT_NOT_FOUND = "SNAPSHOT_NOT_FOUND"
    JOB_NOT_FOUND = "JOB_NOT_FOUND"
    JOB_CONFLICT = "JOB_CONFLICT"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class UniLoomError(Exception):
    """Base domain exception carrying a structured error code and optional details."""

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        """Serializes the error into a structured dictionary."""
        return {
            "code": self.code.value,
            "message": self.message,
            "details": self.details,
        }

# Copyright (c) 2024-2026, Harry Huang
# @ BSD 3-Clause License
"""Pydantic v2 domain models for UniLoom L1-L2 layers."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class BlobStatus(StrEnum):
    """Storage locality state of an L1 Blob record."""

    LOCAL_MOUNTED = "local_mounted"
    CACHED_CAS = "cached_cas"
    REMOTE_ONLY = "remote_only"


class SnapshotSourceType(StrEnum):
    """Origin type of an L2 Snapshot."""

    LOCAL = "local"
    REMOTE = "remote"
    HYBRID = "hybrid"


class SnapshotRecord(BaseModel):
    """L2 immutable version snapshot manifest header."""

    id: str
    label: str
    source_type: SnapshotSourceType
    version_tag: str | None = None
    is_active: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class VfsEntryType(StrEnum):
    """Node type inside the L2 virtual filesystem."""

    FILE = "file"
    FOLDER = "folder"

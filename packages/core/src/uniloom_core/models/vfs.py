# Copyright (c) 2024-2026, Harry Huang
# @ BSD 3-Clause License
"""Pydantic v2 models for L2 VFS browsing, tree expansion, and search."""

from enum import StrEnum

from pydantic import BaseModel, Field

from uniloom_core.models.domain import VfsEntryType


class PaginatedResult[T](BaseModel):
    """Generic offset/limit pagination response wrapper."""

    items: list[T]
    total: int
    offset: int
    limit: int
    has_more: bool


class VfsNodeItem(BaseModel):
    """Single file or folder item returned by VFS list and search queries."""

    id: int
    snapshot_id: str
    name: str
    path: str
    parent_path: str | None = None
    entry_type: VfsEntryType
    size: int = 0
    blob_id: int | None = None
    layer_priority: int = 0
    children_count: int = 0


class VfsTreeNode(BaseModel):
    """Single directory node returned by lazy VFS tree expansion."""

    name: str
    path: str
    has_subdirectories: bool = False
    children_count: int = 0


class VfsListInput(BaseModel):
    """Input parameters for paginated directory listing."""

    snapshot_id: str | None = None
    path: str = ""
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=100, ge=1, le=1000)


class VfsSearchField(StrEnum):
    """Searchable VFS metadata field."""

    NAME = "name"
    PATH = "path"


class VfsSearchInput(BaseModel):
    """Input parameters for paginated VFS search."""

    snapshot_id: str | None = None
    query: str = ""
    field: VfsSearchField = VfsSearchField.PATH
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=100, ge=1, le=1000)

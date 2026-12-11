# Copyright (c) 2024-2026, Harry Huang
# @ BSD 3-Clause License
"""Pydantic v2 models for workspace configuration, mounts, and scan actions."""

from datetime import datetime

from pydantic import BaseModel, Field


class MountConfig(BaseModel):
    """Read-only local source mount attached to a workspace."""

    id: str
    path: str
    mount_point: str = ""
    priority: int = 0


class WorkspaceConfig(BaseModel):
    """Persisted workspace configuration stored in `.uniloom/workspace.toml`."""

    schema_version: int = 1
    id: str
    name: str
    plugin_id: str = "generic-unity"
    created_at: datetime
    mounts: list[MountConfig] = Field(default_factory=list)


class AddMountInput(BaseModel):
    """Input payload for attaching a read-only local directory mount."""

    path: str
    mount_point: str = ""
    priority: int = 0


class OpenWorkspaceInput(BaseModel):
    """Input payload for opening or initializing a self-contained workspace."""

    workspace_dir: str
    name: str | None = None
    create_if_missing: bool = True
    mount_self: bool = False
    mounts: list[AddMountInput] = Field(default_factory=list)


class WorkspaceSummary(BaseModel):
    """Public summary of an open workspace."""

    id: str
    name: str
    workspace_dir: str
    plugin_id: str
    mounts: list[MountConfig] = Field(default_factory=list)
    active_snapshot_id: str | None = None
    created_at: datetime


class ScanWorkspaceInput(BaseModel):
    """Input payload for scanning mounted local directories into a new snapshot."""

    label: str | None = None
    version_tag: str | None = None


class ScanWorkspaceResult(BaseModel):
    """Result summary returned when a local scan job is submitted."""

    job_id: str
    workspace_id: str
    message: str

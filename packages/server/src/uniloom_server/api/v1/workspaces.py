# Copyright (c) 2024-2026, Harry Huang
# @ BSD 3-Clause License
"""Thin HTTP routes for workspace management, mounts, and snapshot scanning."""

from fastapi import APIRouter
from pydantic import BaseModel
from uniloom_core.models import (
    AddMountInput,
    MountConfig,
    OpenWorkspaceInput,
    ScanWorkspaceInput,
    ScanWorkspaceResult,
    SnapshotRecord,
    WorkspaceSummary,
)

from uniloom_server.deps import AppCtxDep

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


class CloseWorkspaceResponse(BaseModel):
    """Confirmation payload after closing a workspace."""

    workspace_id: str
    closed: bool = True


class RemoveMountResponse(BaseModel):
    """Confirmation payload after removing a workspace mount."""

    workspace_id: str
    mount_id: str
    removed: bool = True


@router.post("/open")
async def open_workspace(body: OpenWorkspaceInput, ctx: AppCtxDep) -> WorkspaceSummary:
    """Opens an existing `.uniloom/` workspace or initializes a new one."""
    return await ctx.workspaces.open_workspace(body)


@router.get("")
async def list_workspaces(ctx: AppCtxDep) -> list[WorkspaceSummary]:
    """Lists all currently open workspaces."""
    return await ctx.workspaces.list_workspaces()


@router.get("/{workspace_id}")
async def get_workspace(workspace_id: str, ctx: AppCtxDep) -> WorkspaceSummary:
    """Gets summary metadata for a single open workspace."""
    return await ctx.workspaces.get_workspace(workspace_id)


@router.post("/{workspace_id}/close")
async def close_workspace(workspace_id: str, ctx: AppCtxDep) -> CloseWorkspaceResponse:
    """Closes an open workspace and releases its database connection."""
    await ctx.workspaces.close_workspace(workspace_id)
    return CloseWorkspaceResponse(workspace_id=workspace_id)


@router.post("/{workspace_id}/mounts")
async def add_mount(workspace_id: str, body: AddMountInput, ctx: AppCtxDep) -> MountConfig:
    """Attaches a read-only local directory mount to the workspace."""
    return await ctx.workspaces.add_mount(workspace_id, body)


@router.delete("/{workspace_id}/mounts/{mount_id}")
async def remove_mount(workspace_id: str, mount_id: str, ctx: AppCtxDep) -> RemoveMountResponse:
    """Removes a mount from the workspace configuration."""
    await ctx.workspaces.remove_mount(workspace_id, mount_id)
    return RemoveMountResponse(workspace_id=workspace_id, mount_id=mount_id)


@router.get("/{workspace_id}/snapshots")
async def list_snapshots(workspace_id: str, ctx: AppCtxDep) -> list[SnapshotRecord]:
    """Lists all snapshots stored in the workspace."""
    return await ctx.workspaces.list_snapshots(workspace_id)


@router.post("/{workspace_id}/snapshots/scan", status_code=202)
async def scan_workspace(
    workspace_id: str,
    ctx: AppCtxDep,
    body: ScanWorkspaceInput | None = None,
) -> ScanWorkspaceResult:
    """Starts an asynchronous local mount scan to build a new active snapshot."""
    return await ctx.workspaces.start_scan_job(workspace_id, body)


@router.post("/{workspace_id}/snapshots/{snapshot_id}/activate")
async def activate_snapshot(workspace_id: str, snapshot_id: str, ctx: AppCtxDep) -> SnapshotRecord:
    """Activates the specified snapshot as the workspace's active view."""
    return await ctx.workspaces.activate_snapshot(workspace_id, snapshot_id)

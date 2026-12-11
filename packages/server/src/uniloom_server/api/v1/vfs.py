# Copyright (c) 2024-2026, Harry Huang
# @ BSD 3-Clause License
"""Thin HTTP routes for L2 VFS listing, lazy tree expansion, and search."""

from typing import Annotated

from fastapi import APIRouter, Query
from uniloom_core.models import (
    PaginatedResult,
    VfsListInput,
    VfsNodeItem,
    VfsSearchInput,
    VfsTreeNode,
)

from uniloom_server.deps import AppCtxDep

router = APIRouter(prefix="/workspaces/{workspace_id}/vfs", tags=["vfs"])


@router.get("/list")
async def list_vfs_entries(
    workspace_id: str,
    params: Annotated[VfsListInput, Query()],
    ctx: AppCtxDep,
) -> PaginatedResult[VfsNodeItem]:
    """Lists direct children under a VFS directory using offset/limit pagination."""
    return await ctx.vfs.list_entries(workspace_id, params)


@router.get("/tree")
async def get_vfs_tree(
    workspace_id: str,
    ctx: AppCtxDep,
    path: str = "",
    snapshot_id: str | None = None,
) -> list[VfsTreeNode]:
    """Returns a single layer of subdirectory nodes for lazy tree expansion."""
    return await ctx.vfs.get_tree(workspace_id, path=path, snapshot_id=snapshot_id)


@router.get("/search")
async def search_vfs_entries(
    workspace_id: str,
    params: Annotated[VfsSearchInput, Query()],
    ctx: AppCtxDep,
) -> PaginatedResult[VfsNodeItem]:
    """Searches VFS entries by name or path with offset/limit pagination."""
    return await ctx.vfs.search_entries(workspace_id, params)

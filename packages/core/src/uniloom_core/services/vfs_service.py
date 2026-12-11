# Copyright (c) 2024-2026, Harry Huang
# @ BSD 3-Clause License
"""Application service for L2 VFS listing, lazy tree expansion, and search."""

from __future__ import annotations

from typing import TYPE_CHECKING

from uniloom_core.errors import ErrorCode, UniLoomError
from uniloom_core.models.vfs import (
    PaginatedResult,
    VfsListInput,
    VfsNodeItem,
    VfsSearchInput,
    VfsTreeNode,
)
from uniloom_core.paths import normalize_vfs_path

if TYPE_CHECKING:
    from uniloom_core.context import WorkspaceRegistry
    from uniloom_core.services.workspace_service import WorkspaceHandle


class VfsService:
    """Serves L2 virtual filesystem browsing, lazy tree loading, and search queries."""

    def __init__(self, registry: WorkspaceRegistry) -> None:
        self._registry = registry

    async def list_entries(self, workspace_id: str, data: VfsListInput) -> PaginatedResult[VfsNodeItem]:
        """Lists direct children under a VFS path with offset/limit pagination."""
        handle = self._registry.require(workspace_id)
        snapshot_id = await self._resolve_snapshot_id(handle, data.snapshot_id)
        parent_path = normalize_vfs_path(data.path)

        items, total = await handle.db.list_vfs_entries(
            snapshot_id=snapshot_id,
            parent_path=parent_path,
            offset=data.offset,
            limit=data.limit,
        )
        return PaginatedResult[VfsNodeItem](
            items=items,
            total=total,
            offset=data.offset,
            limit=data.limit,
            has_more=(data.offset + len(items)) < total,
        )

    async def get_tree(
        self,
        workspace_id: str,
        *,
        path: str = "",
        snapshot_id: str | None = None,
    ) -> list[VfsTreeNode]:
        """Returns a single layer of subdirectory nodes for lazy tree expansion."""
        handle = self._registry.require(workspace_id)
        resolved_snap = await self._resolve_snapshot_id(handle, snapshot_id)
        parent_path = normalize_vfs_path(path)
        return await handle.db.get_vfs_tree(snapshot_id=resolved_snap, parent_path=parent_path)

    async def search_entries(self, workspace_id: str, data: VfsSearchInput) -> PaginatedResult[VfsNodeItem]:
        """Searches VFS entries by name or path with offset/limit pagination."""
        handle = self._registry.require(workspace_id)
        snapshot_id = await self._resolve_snapshot_id(handle, data.snapshot_id)

        items, total = await handle.db.search_vfs_entries(
            snapshot_id=snapshot_id,
            query=data.query,
            field=data.field,
            offset=data.offset,
            limit=data.limit,
        )
        return PaginatedResult[VfsNodeItem](
            items=items,
            total=total,
            offset=data.offset,
            limit=data.limit,
            has_more=(data.offset + len(items)) < total,
        )

    async def _resolve_snapshot_id(self, handle: WorkspaceHandle, requested_id: str | None) -> str:
        if requested_id is not None:
            snapshot = await handle.db.get_snapshot(requested_id)
            if snapshot is None:
                raise UniLoomError(
                    ErrorCode.SNAPSHOT_NOT_FOUND,
                    f"Snapshot not found: {requested_id}",
                    details={"snapshot_id": requested_id},
                )
            return snapshot.id

        active = await handle.db.get_active_snapshot()
        if active is None:
            raise UniLoomError(
                ErrorCode.SNAPSHOT_NOT_FOUND,
                f"Workspace '{handle.workspace_id}' has no active snapshot yet",
                details={"workspace_id": handle.workspace_id},
            )
        return active.id

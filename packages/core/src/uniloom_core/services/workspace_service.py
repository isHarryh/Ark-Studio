# Copyright (c) 2024-2026, Harry Huang
# @ BSD 3-Clause License
"""Application service for workspace lifecycle, mounts, snapshots, and local scans."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from loguru import logger

from uniloom_core.errors import ErrorCode, UniLoomError
from uniloom_core.models.domain import SnapshotRecord
from uniloom_core.models.workspace import (
    AddMountInput,
    MountConfig,
    OpenWorkspaceInput,
    ScanWorkspaceInput,
    ScanWorkspaceResult,
    WorkspaceSummary,
)
from uniloom_core.pipeline.jobs import JobContext, JobManager
from uniloom_core.pipeline.scanner import scan_local_mounts
from uniloom_core.storage.database import WorkspaceDatabase
from uniloom_core.storage.workspace_store import WorkspaceStore

if TYPE_CHECKING:
    from uniloom_core.context import WorkspaceRegistry


def _resolve_workspace_dir(path_str: str) -> Path:
    """Expands and resolves a workspace directory path outside the event loop."""
    return Path(path_str).expanduser().resolve()


@dataclass(slots=True)
class WorkspaceHandle:
    """Runtime handle binding an open `WorkspaceStore` and its `WorkspaceDatabase`."""

    store: WorkspaceStore
    db: WorkspaceDatabase

    @property
    def workspace_id(self) -> str:
        """Returns the workspace identifier."""
        return self.store.config.id


class WorkspaceService:
    """Manages opening/closing workspaces, read-only mounts, snapshots, and index scan jobs."""

    def __init__(self, registry: WorkspaceRegistry, job_manager: JobManager) -> None:
        self._registry = registry
        self._job_manager = job_manager
        self._open_lock = asyncio.Lock()

    async def open_workspace(self, data: OpenWorkspaceInput) -> WorkspaceSummary:
        """Opens or initializes a `.uniloom/` workspace and registers it in the runtime."""
        if not data.workspace_dir.strip():
            raise UniLoomError(
                ErrorCode.WORKSPACE_INVALID_PATH,
                "Workspace directory path must not be empty",
                details={"path": data.workspace_dir},
            )

        async with self._open_lock:
            resolved_dir = await asyncio.to_thread(_resolve_workspace_dir, data.workspace_dir)
            existing = self._registry.find_by_dir(resolved_dir, already_resolved=True)
            if existing is not None:
                await asyncio.to_thread(
                    existing.store.apply_mounts,
                    mount_self=data.mount_self,
                    mounts=data.mounts,
                    ignore_duplicate=True,
                )
                return await self._to_summary(existing)

            store = await asyncio.to_thread(
                WorkspaceStore.open_or_create,
                data.workspace_dir,
                name=data.name,
                create_if_missing=data.create_if_missing,
                mount_self=data.mount_self,
                initial_mounts=data.mounts,
            )
            db = WorkspaceDatabase(store.db_path)
            handle = WorkspaceHandle(store=store, db=db)
            try:
                await db.initialize()
                self._registry.register(handle)
                return await self._to_summary(handle)
            except Exception:
                self._registry.discard(handle.workspace_id)
                await db.close()
                raise

    async def list_workspaces(self) -> list[WorkspaceSummary]:
        """Lists all currently open workspaces."""
        return [await self._to_summary(handle) for handle in self._registry.list_all()]

    async def get_workspace(self, workspace_id: str) -> WorkspaceSummary:
        """Gets summary information for an open workspace."""
        handle = self._registry.require(workspace_id)
        return await self._to_summary(handle)

    async def close_workspace(self, workspace_id: str) -> None:
        """Closes a workspace and releases its SQLite connection, rejecting if workspace jobs are active."""
        self._registry.require(workspace_id)
        if self._job_manager.has_active_jobs_with_key_prefix(f"workspace:{workspace_id}:"):
            raise UniLoomError(
                ErrorCode.JOB_CONFLICT,
                f"Cannot close workspace '{workspace_id}' while jobs are still running",
                details={"workspace_id": workspace_id},
            )
        handle = self._registry.pop(workspace_id)
        await handle.db.close()
        logger.info("Closed workspace '{}'", workspace_id)

    async def add_mount(self, workspace_id: str, data: AddMountInput) -> MountConfig:
        """Attaches a read-only local directory mount to an open workspace."""
        handle = self._registry.require(workspace_id)
        return await asyncio.to_thread(handle.store.add_mount, data)

    async def remove_mount(self, workspace_id: str, mount_id: str) -> None:
        """Removes a mount from an open workspace."""
        handle = self._registry.require(workspace_id)
        await asyncio.to_thread(handle.store.remove_mount, mount_id)

    async def list_snapshots(self, workspace_id: str) -> list[SnapshotRecord]:
        """Lists all snapshots stored in a workspace."""
        handle = self._registry.require(workspace_id)
        return await handle.db.list_snapshots()

    async def activate_snapshot(self, workspace_id: str, snapshot_id: str) -> SnapshotRecord:
        """Activates a specific snapshot as the workspace's active view."""
        handle = self._registry.require(workspace_id)
        return await handle.db.activate_snapshot(snapshot_id)

    async def start_scan_job(
        self,
        workspace_id: str,
        data: ScanWorkspaceInput | None = None,
    ) -> ScanWorkspaceResult:
        """Submits an asynchronous job to scan mounted local directories into a new snapshot."""
        handle = self._registry.require(workspace_id)
        params = data or ScanWorkspaceInput()

        async def _runner(job_ctx: JobContext) -> dict[str, Any]:
            snapshot = await scan_local_mounts(
                store=handle.store,
                db=handle.db,
                job_ctx=job_ctx,
                label=params.label,
                version_tag=params.version_tag,
            )
            return {
                "workspace_id": workspace_id,
                "snapshot_id": snapshot.id,
                "file_count": snapshot.metadata.get("file_count", 0),
                "folder_count": snapshot.metadata.get("folder_count", 0),
            }

        job_info = await self._job_manager.submit(
            title=f"Scan workspace '{handle.store.config.name}'",
            runner=_runner,
            exclusive_keys={f"workspace:{workspace_id}:scan"},
        )
        return ScanWorkspaceResult(
            job_id=job_info.id,
            workspace_id=workspace_id,
            message="Workspace scan job started",
        )

    async def _to_summary(self, handle: WorkspaceHandle) -> WorkspaceSummary:
        active = await handle.db.get_active_snapshot()
        cfg = handle.store.config
        return WorkspaceSummary(
            id=cfg.id,
            name=cfg.name,
            workspace_dir=str(handle.store.workspace_dir),
            plugin_id=cfg.plugin_id,
            mounts=list(cfg.mounts),
            active_snapshot_id=active.id if active is not None else None,
            created_at=cfg.created_at,
        )

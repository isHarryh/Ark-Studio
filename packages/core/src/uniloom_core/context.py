# Copyright (c) 2024-2026, Harry Huang
# @ BSD 3-Clause License
"""Standalone application runtime context decoupled from web frameworks."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from loguru import logger

from uniloom_core.errors import ErrorCode, UniLoomError
from uniloom_core.pipeline.jobs import JobManager
from uniloom_core.services.vfs_service import VfsService
from uniloom_core.services.workspace_service import WorkspaceHandle, WorkspaceService


class WorkspaceRegistry:
    """In-memory registry of currently open workspaces keyed by workspace ID."""

    def __init__(self) -> None:
        self._handles: dict[str, WorkspaceHandle] = {}

    def register(self, handle: WorkspaceHandle) -> None:
        """Registers an open workspace handle, rejecting duplicate workspace IDs."""
        existing = self._handles.get(handle.workspace_id)
        if existing is not None:
            raise UniLoomError(
                ErrorCode.WORKSPACE_ALREADY_OPEN,
                f"Workspace ID '{handle.workspace_id}' is already open at {existing.store.workspace_dir}",
                details={"workspace_id": handle.workspace_id, "existing_dir": str(existing.store.workspace_dir)},
            )
        self._handles[handle.workspace_id] = handle

    def require(self, workspace_id: str) -> WorkspaceHandle:
        """Gets an open workspace handle or raises `WORKSPACE_NOT_FOUND`."""
        handle = self._handles.get(workspace_id)
        if handle is None:
            raise UniLoomError(
                ErrorCode.WORKSPACE_NOT_FOUND,
                f"Workspace is not open: {workspace_id}",
                details={"workspace_id": workspace_id},
            )
        return handle

    def find_by_dir(self, workspace_dir: Path, *, already_resolved: bool = False) -> WorkspaceHandle | None:
        """Finds an open workspace handle matching the resolved directory path."""
        resolved = workspace_dir if already_resolved else workspace_dir.expanduser().resolve()
        for handle in self._handles.values():
            if handle.store.workspace_dir == resolved:
                return handle
        return None

    def pop(self, workspace_id: str) -> WorkspaceHandle:
        """Removes and returns an open workspace handle or raises `WORKSPACE_NOT_FOUND`."""
        handle = self.require(workspace_id)
        del self._handles[workspace_id]
        return handle

    def discard(self, workspace_id: str) -> None:
        """Removes a workspace handle if present without raising."""
        self._handles.pop(workspace_id, None)

    def drain(self) -> list[WorkspaceHandle]:
        """Removes and returns all registered workspace handles."""
        handles = list(self._handles.values())
        self._handles.clear()
        return handles

    def list_all(self) -> list[WorkspaceHandle]:
        """Returns all open workspace handles."""
        return list(self._handles.values())


class AppContext:
    """Standalone runtime aggregating workspace registry, jobs, and services."""

    def __init__(self) -> None:
        self.registry = WorkspaceRegistry()
        self.jobs = JobManager()
        self.workspaces = WorkspaceService(self.registry, self.jobs)
        self.vfs = VfsService(self.registry)

    @classmethod
    @asynccontextmanager
    async def create(cls) -> AsyncGenerator[AppContext, None]:
        """Creates and manages an `AppContext` lifecycle without any HTTP framework."""
        ctx = cls()
        logger.info("UniLoom AppContext initialized")
        try:
            yield ctx
        finally:
            await ctx.close()

    async def close(self) -> None:
        """Gracefully stops active jobs and closes all open workspace databases."""
        await self.jobs.shutdown()
        for handle in self.registry.drain():
            try:
                await handle.db.close()
            except Exception as exc:
                logger.opt(exception=exc).error("Failed to close workspace '{}'", handle.workspace_id)
        logger.info("UniLoom AppContext closed")

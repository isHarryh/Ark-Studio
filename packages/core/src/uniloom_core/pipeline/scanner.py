# Copyright (c) 2024-2026, Harry Huang
# @ BSD 3-Clause License
"""Local read-only mount scanner building L1 blobs and L2 virtual file snapshots."""

from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from loguru import logger

from uniloom_core.errors import ErrorCode, UniLoomError
from uniloom_core.models.domain import SnapshotRecord, VfsEntryType
from uniloom_core.models.workspace import MountConfig
from uniloom_core.paths import normalize_mount_point
from uniloom_core.pipeline.jobs import JobContext
from uniloom_core.storage.database import LocalBlobInput, VirtualFileInput, WorkspaceDatabase
from uniloom_core.storage.workspace_store import WorkspaceStore


@dataclass(slots=True)
class _CollectedScan:
    blobs: list[LocalBlobInput]
    entries: list[VirtualFileInput]
    file_count: int
    folder_count: int


def _parent_of(posix_path: str) -> str | None:
    return posix_path.rsplit("/", 1)[0] if "/" in posix_path else None


def _set_folder(
    vpath: str,
    priority: int,
    folders: dict[str, VirtualFileInput],
    files: dict[str, VirtualFileInput],
) -> None:
    files.pop(vpath, None)
    folders[vpath] = VirtualFileInput(
        path=vpath,
        name=vpath.rsplit("/", 1)[-1],
        parent_path=_parent_of(vpath),
        entry_type=VfsEntryType.FOLDER,
        size=0,
        layer_priority=priority,
    )


def _ensure_ancestors(
    vpath: str,
    priority: int,
    folders: dict[str, VirtualFileInput],
    files: dict[str, VirtualFileInput],
) -> None:
    parent = _parent_of(vpath)
    while parent is not None:
        _set_folder(parent, priority, folders, files)
        parent = _parent_of(parent)


def _prune_shadowed_subtree(
    vpath: str,
    folders: dict[str, VirtualFileInput],
    files: dict[str, VirtualFileInput],
) -> None:
    if vpath not in folders:
        return
    del folders[vpath]
    child_prefix = f"{vpath}/"
    for key in [k for k in folders if k.startswith(child_prefix)]:
        del folders[key]
    for key in [k for k in files if k.startswith(child_prefix)]:
        del files[key]


def _scan_mounts_sync(
    store: WorkspaceStore,
    mounts: list[MountConfig],
    report_progress: Callable[[str], object],
) -> _CollectedScan:
    blobs_by_key: dict[tuple[str, str], LocalBlobInput] = {}
    files_by_path: dict[str, VirtualFileInput] = {}
    folders_by_path: dict[str, VirtualFileInput] = {}

    resolved_mounts = [(mount, store.resolve_mount_path(mount)) for mount in mounts]
    scanned = 0
    for mount, root in sorted(resolved_mounts, key=lambda pair: (pair[0].priority, pair[0].id)):
        if not root.exists() or not root.is_dir():
            raise UniLoomError(
                ErrorCode.MOUNT_INVALID_PATH,
                f"Mount directory does not exist: {root}",
                details={"mount_id": mount.id, "path": str(root)},
            )

        prefix = normalize_mount_point(mount.mount_point)
        if prefix:
            _set_folder(prefix, mount.priority, folders_by_path, files_by_path)
            _ensure_ancestors(prefix, mount.priority, folders_by_path, files_by_path)

        for current_dir, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))

            cur_path = Path(current_dir)
            rel_dir = cur_path.relative_to(root).as_posix()
            rel_dir = "" if rel_dir == "." else rel_dir

            for dirname in dirnames:
                rel_sub = f"{rel_dir}/{dirname}" if rel_dir else dirname
                vpath = f"{prefix}/{rel_sub}" if prefix else rel_sub
                _set_folder(vpath, mount.priority, folders_by_path, files_by_path)
                _ensure_ancestors(vpath, mount.priority, folders_by_path, files_by_path)
                scanned += 1
                if scanned % 200 == 0:
                    report_progress(f"Scanned {scanned} entries...")

            for filename in sorted(filenames):
                if filename.startswith("."):
                    continue
                file_path = cur_path / filename
                try:
                    stat = file_path.stat()
                except OSError as exc:
                    logger.warning("Skipping unreadable file {}: {}", file_path, exc)
                    continue

                rel_file = f"{rel_dir}/{filename}" if rel_dir else filename
                vpath = f"{prefix}/{rel_file}" if prefix else rel_file
                blob_key = (mount.id, rel_file)
                blobs_by_key[blob_key] = LocalBlobInput(
                    mount_id=mount.id,
                    local_path=rel_file,
                    size=stat.st_size,
                    mtime_ns=stat.st_mtime_ns,
                )

                _prune_shadowed_subtree(vpath, folders_by_path, files_by_path)
                files_by_path[vpath] = VirtualFileInput(
                    path=vpath,
                    name=filename,
                    parent_path=_parent_of(vpath),
                    entry_type=VfsEntryType.FILE,
                    size=stat.st_size,
                    layer_priority=mount.priority,
                    blob_key=blob_key,
                )
                _ensure_ancestors(vpath, mount.priority, folders_by_path, files_by_path)
                scanned += 1
                if scanned % 200 == 0:
                    report_progress(f"Scanned {scanned} entries...")

    return _CollectedScan(
        blobs=list(blobs_by_key.values()),
        entries=[*folders_by_path.values(), *files_by_path.values()],
        file_count=len(files_by_path),
        folder_count=len(folders_by_path),
    )


async def scan_local_mounts(
    *,
    store: WorkspaceStore,
    db: WorkspaceDatabase,
    job_ctx: JobContext,
    label: str | None = None,
    version_tag: str | None = None,
) -> SnapshotRecord:
    """Scans all read-only mounts of a workspace and persists a new active L2 snapshot."""
    mounts = list(store.config.mounts)

    job_ctx.update_message(f"Scanning {len(mounts)} mount(s)...")
    loop = asyncio.get_running_loop()
    collected = await asyncio.to_thread(
        _scan_mounts_sync,
        store,
        mounts,
        lambda msg: loop.call_soon_threadsafe(job_ctx.update_message, msg),
    )

    total_entries = max(len(collected.entries), 1)
    job_ctx.update_progress(
        0,
        total_entries,
        message=f"Writing {collected.file_count} files and {collected.folder_count} folders to index...",
    )

    now = datetime.now(UTC)
    snapshot = await db.write_local_snapshot(
        snapshot_id=f"local-{now.strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}",
        label=label or f"Local scan ({now.strftime('%Y-%m-%d %H:%M:%S UTC')})",
        version_tag=version_tag,
        metadata={
            "mount_ids": [mount.id for mount in mounts],
            "file_count": collected.file_count,
            "folder_count": collected.folder_count,
        },
        blobs=collected.blobs,
        entries=collected.entries,
        activate=True,
    )

    job_ctx.update_progress(
        total_entries,
        total_entries,
        message=f"Indexed {collected.file_count} files and {collected.folder_count} folders",
    )
    logger.info(
        "Created local snapshot '{}' for workspace '{}' ({} files, {} folders)",
        snapshot.id,
        store.config.id,
        collected.file_count,
        collected.folder_count,
    )
    return snapshot

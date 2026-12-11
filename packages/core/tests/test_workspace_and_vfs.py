# Copyright (c) 2024-2026, Harry Huang
# @ BSD 3-Clause License
"""Tests for standalone AppContext, dual-mode `.uniloom/` workspaces, scanning, and VFS queries."""

import asyncio
from pathlib import Path

import pytest
from uniloom_core.context import AppContext
from uniloom_core.errors import ErrorCode, UniLoomError
from uniloom_core.models import (
    AddMountInput,
    JobStatus,
    OpenWorkspaceInput,
    ScanWorkspaceInput,
    VfsEntryType,
    VfsListInput,
    VfsSearchField,
    VfsSearchInput,
)


def _write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


async def test_embedded_workspace_persistence_and_vfs(tmp_path: Path) -> None:
    repo_dir = tmp_path / "my_assets_repo"
    _write_bytes(repo_dir / "ab" / "char" / "char_01.ab", b"114514")
    _write_bytes(repo_dir / "ab" / "ui" / "icon_01.ab", b"799799")
    _write_bytes(repo_dir / "readme.txt", b"Ciallo~")
    _write_bytes(repo_dir / ".DS_Store", b"ignored")

    async with AppContext.create() as ctx:
        with pytest.raises(UniLoomError) as not_init:
            await ctx.workspaces.open_workspace(
                OpenWorkspaceInput(workspace_dir=str(repo_dir), create_if_missing=False)
            )
        assert not_init.value.code == ErrorCode.WORKSPACE_NOT_FOUND
        assert not (repo_dir / ".uniloom").exists()

        summary = await ctx.workspaces.open_workspace(OpenWorkspaceInput(workspace_dir=str(repo_dir), mount_self=True))
        ws_id = summary.id
        assert (repo_dir / ".uniloom" / "workspace.toml").is_file()
        assert len(summary.mounts) == 1
        assert summary.mounts[0].path == "."

        scan_res = await ctx.workspaces.start_scan_job(ws_id)
        job = await ctx.jobs.wait_for_job(scan_res.job_id)
        assert job.status == JobStatus.COMPLETED
        assert job.result["file_count"] == 3
        active_snap = job.result["snapshot_id"]

        root_page = await ctx.vfs.list_entries(ws_id, VfsListInput(path="", offset=0, limit=10))
        assert [item.name for item in root_page.items] == ["ab", "readme.txt"]
        assert root_page.items[0].children_count == 2

        ab_tree = await ctx.vfs.get_tree(ws_id, path="ab")
        assert [node.path for node in ab_tree] == ["ab/char", "ab/ui"]

        cn_res = await ctx.vfs.search_entries(ws_id, VfsSearchInput(query="char_0", field=VfsSearchField.NAME))
        assert cn_res.total == 1
        assert cn_res.items[0].path == "ab/char/char_01.ab"

        short_res = await ctx.vfs.search_entries(ws_id, VfsSearchInput(query="ui", field=VfsSearchField.PATH))
        assert {item.path for item in short_res.items} == {"ab/ui", "ab/ui/icon_01.ab"}

        hidden_res = await ctx.vfs.search_entries(ws_id, VfsSearchInput(query="uniloom", field=VfsSearchField.PATH))
        assert hidden_res.total == 0

    async with AppContext.create() as fresh_ctx:
        reloaded = await fresh_ctx.workspaces.open_workspace(
            OpenWorkspaceInput(workspace_dir=str(repo_dir), create_if_missing=False)
        )
        assert reloaded.id == ws_id
        assert reloaded.active_snapshot_id == active_snap


async def test_external_readonly_mounts_overlay_and_snapshots(tmp_path: Path) -> None:
    ws_dir = tmp_path / "managed_ws"
    base_dir = tmp_path / "game_base"
    hotfix_dir = tmp_path / "game_hotfix"

    _write_bytes(base_dir / "bundles" / "a.ab", b"base-v1")
    _write_bytes(base_dir / "bundles" / "b.ab", b"base-only")
    _write_bytes(base_dir / "replaced_dir" / "orphan.ab", b"pruned")
    _write_bytes(base_dir / "promoted_dir", b"lower-file")

    _write_bytes(hotfix_dir / "bundles" / "a.ab", b"hotfix-v2-longer")
    _write_bytes(hotfix_dir / "bundles" / "d.ab", b"hotfix-new")
    _write_bytes(hotfix_dir / "replaced_dir", b"file-wins")
    _write_bytes(hotfix_dir / "promoted_dir" / "child.ab", b"folder-wins")

    base_before = sorted(p.relative_to(base_dir).as_posix() for p in base_dir.rglob("*"))

    async with AppContext.create() as ctx:
        summary = await ctx.workspaces.open_workspace(
            OpenWorkspaceInput(
                workspace_dir=str(ws_dir),
                mount_self=False,
                mounts=[
                    AddMountInput(path=str(base_dir), priority=0),
                    AddMountInput(path=str(hotfix_dir), priority=10),
                ],
            )
        )

        job_1 = await ctx.jobs.wait_for_job(
            (await ctx.workspaces.start_scan_job(summary.id, ScanWorkspaceInput(label="S1"))).job_id
        )
        snap_1_id = job_1.result["snapshot_id"]

        assert sorted(p.relative_to(base_dir).as_posix() for p in base_dir.rglob("*")) == base_before
        assert not (base_dir / ".uniloom").exists()

        root_items = await ctx.vfs.list_entries(summary.id, VfsListInput(path="", offset=0, limit=20))
        by_name = {item.name: item for item in root_items.items}
        assert by_name["replaced_dir"].entry_type == VfsEntryType.FILE
        assert by_name["promoted_dir"].entry_type == VfsEntryType.FOLDER
        assert (await ctx.vfs.search_entries(summary.id, VfsSearchInput(query="orphan"))).total == 0

        page1 = await ctx.vfs.list_entries(summary.id, VfsListInput(path="bundles", offset=0, limit=2))
        assert page1.total == 3
        assert page1.has_more is True
        assert page1.items[0].name == "a.ab"
        assert page1.items[0].size == len(b"hotfix-v2-longer")

        _write_bytes(hotfix_dir / "bundles" / "e.ab", b"v2")
        job_2 = await ctx.jobs.wait_for_job(
            (await ctx.workspaces.start_scan_job(summary.id, ScanWorkspaceInput(label="S2"))).job_id
        )
        assert job_2.result["snapshot_id"] != snap_1_id

        activated = await ctx.workspaces.activate_snapshot(summary.id, snap_1_id)
        assert activated.is_active is True
        assert (await ctx.vfs.list_entries(summary.id, VfsListInput(path="bundles"))).total == 3


async def test_close_workspace_rejects_while_job_active(tmp_path: Path) -> None:
    ws_dir = tmp_path / "ws_guard"
    async with AppContext.create() as ctx:
        summary = await ctx.workspaces.open_workspace(OpenWorkspaceInput(workspace_dir=str(ws_dir)))
        started = asyncio.Event()
        release = asyncio.Event()

        async def blocking_job(_: object) -> dict[str, str]:
            started.set()
            await release.wait()
            return {}

        job_info = await ctx.jobs.submit(
            title="Blocking",
            runner=blocking_job,
            exclusive_keys={f"workspace:{summary.id}:scan"},
        )
        await asyncio.wait_for(started.wait(), timeout=2.0)

        with pytest.raises(UniLoomError) as conflict:
            await ctx.workspaces.close_workspace(summary.id)
        assert conflict.value.code == ErrorCode.JOB_CONFLICT

        release.set()
        await ctx.jobs.wait_for_job(job_info.id)
        await ctx.workspaces.close_workspace(summary.id)

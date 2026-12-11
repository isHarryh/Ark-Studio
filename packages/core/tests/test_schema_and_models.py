# Copyright (c) 2024-2026, Harry Huang
# @ BSD 3-Clause License
"""Tests for L1-L2 SQLite migrations and VFS FTS5/LIKE search."""

from pathlib import Path

import aiosqlite
from uniloom_core.models import VfsEntryType, VfsSearchField
from uniloom_core.storage.database import VirtualFileInput, WorkspaceDatabase


async def test_migration_is_idempotent_and_minimal(tmp_path: Path) -> None:
    db_path = tmp_path / ".uniloom" / "workspace.db"
    db = WorkspaceDatabase(db_path)
    await db.initialize()
    assert await db.get_schema_versions() == [1]
    await db.close()

    await db.initialize()
    assert await db.get_schema_versions() == [1]
    await db.close()

    async with (
        aiosqlite.connect(db_path) as conn,
        conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'") as cur,
    ):
        tables = {str(row[0]) for row in await cur.fetchall()}

    assert {"schema_migrations", "blobs", "snapshots", "virtual_files", "virtual_files_fts"}.issubset(tables)


async def test_search_fts5_quotes_empty_and_like_escapes(tmp_path: Path) -> None:
    db = WorkspaceDatabase(tmp_path / ".uniloom" / "workspace.db")
    await db.initialize()

    try:
        await db.write_local_snapshot(
            snapshot_id="snap-q",
            label="Query Edge Cases",
            version_tag=None,
            metadata={},
            blobs=[],
            entries=[
                VirtualFileInput('quote"name.ab', 'quote"name.ab', None, VfsEntryType.FILE, 1, 0),
                VirtualFileInput("under_score.ab", "under_score.ab", None, VfsEntryType.FILE, 1, 0),
                VirtualFileInput("c_100%.ab", "c_100%.ab", None, VfsEntryType.FILE, 1, 0),
            ],
        )

        _, all_total = await db.search_vfs_entries(
            snapshot_id="snap-q", query="", field=VfsSearchField.PATH, offset=0, limit=10
        )
        assert all_total == 3

        q_items, q_total = await db.search_vfs_entries(
            snapshot_id="snap-q", query='te"na', field=VfsSearchField.NAME, offset=0, limit=10
        )
        assert q_total == 1
        assert q_items[0].name == 'quote"name.ab'

        pct_items, pct_total = await db.search_vfs_entries(
            snapshot_id="snap-q", query="%", field=VfsSearchField.NAME, offset=0, limit=10
        )
        assert pct_total == 1
        assert pct_items[0].name == "c_100%.ab"

        u_items, u_total = await db.search_vfs_entries(
            snapshot_id="snap-q", query="_", field=VfsSearchField.NAME, offset=0, limit=10
        )
        assert u_total == 2
        assert {i.name for i in u_items} == {"under_score.ab", "c_100%.ab"}
    finally:
        await db.close()

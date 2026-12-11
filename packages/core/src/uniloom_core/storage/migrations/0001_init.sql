-- Copyright (c) 2024-2026, Harry Huang
-- @ BSD 3-Clause License
-- Migration 0001: Initialize L1 (Blobs) and L2 (Snapshots, Virtual Files, FTS5) tables.

CREATE TABLE IF NOT EXISTS blobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sha256 TEXT,
    md5 TEXT,
    status TEXT NOT NULL CHECK (status IN ('local_mounted', 'cached_cas', 'remote_only')),
    size INTEGER NOT NULL DEFAULT 0,
    mount_id TEXT,
    local_path TEXT,
    mtime_ns INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_blobs_cas_sha256
    ON blobs (sha256)
    WHERE status = 'cached_cas' AND sha256 IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_blobs_sha256
    ON blobs (sha256)
    WHERE sha256 IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS idx_blobs_mount_path
    ON blobs (mount_id, local_path)
    WHERE mount_id IS NOT NULL AND local_path IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_blobs_status
    ON blobs (status);

CREATE INDEX IF NOT EXISTS idx_blobs_md5
    ON blobs (md5)
    WHERE md5 IS NOT NULL;

CREATE TABLE IF NOT EXISTS snapshots (
    id TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK (source_type IN ('local', 'remote', 'hybrid')),
    version_tag TEXT,
    is_active INTEGER NOT NULL DEFAULT 0 CHECK (is_active IN (0, 1)),
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_snapshots_single_active
    ON snapshots (is_active)
    WHERE is_active = 1;

CREATE TABLE IF NOT EXISTS virtual_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id TEXT NOT NULL REFERENCES snapshots (id) ON DELETE CASCADE,
    path TEXT NOT NULL,
    name TEXT NOT NULL,
    parent_path TEXT,
    entry_type TEXT NOT NULL CHECK (entry_type IN ('file', 'folder')),
    blob_id INTEGER REFERENCES blobs (id) ON DELETE SET NULL,
    size INTEGER NOT NULL DEFAULT 0,
    layer_priority INTEGER NOT NULL DEFAULT 0,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE (snapshot_id, path)
);

CREATE INDEX IF NOT EXISTS idx_vf_snapshot_parent
    ON virtual_files (snapshot_id, parent_path, entry_type DESC, name ASC);

CREATE INDEX IF NOT EXISTS idx_vf_snapshot_name
    ON virtual_files (snapshot_id, name);

CREATE INDEX IF NOT EXISTS idx_vf_blob
    ON virtual_files (blob_id)
    WHERE blob_id IS NOT NULL;

CREATE VIRTUAL TABLE IF NOT EXISTS virtual_files_fts USING fts5(
    name,
    path,
    content='virtual_files',
    content_rowid='id',
    tokenize='trigram'
);

CREATE TRIGGER IF NOT EXISTS virtual_files_ai AFTER INSERT ON virtual_files BEGIN
    INSERT INTO virtual_files_fts (rowid, name, path)
    VALUES (new.id, new.name, new.path);
END;

CREATE TRIGGER IF NOT EXISTS virtual_files_ad AFTER DELETE ON virtual_files BEGIN
    INSERT INTO virtual_files_fts (virtual_files_fts, rowid, name, path)
    VALUES ('delete', old.id, old.name, old.path);
END;

CREATE TRIGGER IF NOT EXISTS virtual_files_au AFTER UPDATE OF name, path ON virtual_files BEGIN
    INSERT INTO virtual_files_fts (virtual_files_fts, rowid, name, path)
    VALUES ('delete', old.id, old.name, old.path);
    INSERT INTO virtual_files_fts (rowid, name, path)
    VALUES (new.id, new.name, new.path);
END;

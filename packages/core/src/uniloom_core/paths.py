# Copyright (c) 2024-2026, Harry Huang
# @ BSD 3-Clause License
"""Shared path normalization and validation helpers for VFS and mount points."""

from uniloom_core.errors import ErrorCode, UniLoomError


def normalize_vfs_path(path: str) -> str | None:
    """Normalizes a VFS path into canonical POSIX form, or returns None for root."""
    parts = [part for part in path.replace("\\", "/").split("/") if part]
    return "/".join(parts) if parts else None


def normalize_mount_point(mount_point: str) -> str:
    """Normalizes a mount point prefix and rejects `.` or `..` traversal segments."""
    raw_parts = mount_point.replace("\\", "/").split("/")
    clean_parts: list[str] = []
    for part in raw_parts:
        if not part:
            continue
        if part in (".", ".."):
            raise UniLoomError(
                ErrorCode.MOUNT_INVALID_PATH,
                f"Mount point must not contain relative segments: {mount_point}",
                details={"mount_point": mount_point},
            )
        clean_parts.append(part)
    return "/".join(clean_parts)

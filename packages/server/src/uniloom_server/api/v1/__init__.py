# Copyright (c) 2024-2026, Harry Huang
# @ BSD 3-Clause License
"""REST and SSE routes for `/api/v1`."""

from fastapi import APIRouter

from uniloom_server.api.v1 import jobs, vfs, workspaces

router = APIRouter(prefix="/api/v1")
router.include_router(workspaces.router)
router.include_router(vfs.router)
router.include_router(jobs.router)

__all__ = ["router"]

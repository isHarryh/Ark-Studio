# Copyright (c) 2024-2026, Harry Huang
# @ BSD 3-Clause License
"""FastAPI application factory, lifespan binding, and unified error handling."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from loguru import logger
from uniloom_core.context import AppContext
from uniloom_core.errors import ErrorCode, UniLoomError

from uniloom_server.api.v1 import router as v1_router

ERROR_STATUS_MAP: dict[ErrorCode, int] = {
    ErrorCode.WORKSPACE_NOT_FOUND: 404,
    ErrorCode.MOUNT_NOT_FOUND: 404,
    ErrorCode.SNAPSHOT_NOT_FOUND: 404,
    ErrorCode.JOB_NOT_FOUND: 404,
    ErrorCode.WORKSPACE_INVALID_PATH: 400,
    ErrorCode.MOUNT_INVALID_PATH: 400,
    ErrorCode.WORKSPACE_ALREADY_OPEN: 409,
    ErrorCode.MOUNT_DUPLICATE: 409,
    ErrorCode.JOB_CONFLICT: 409,
    ErrorCode.INTERNAL_ERROR: 500,
}


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    async with AppContext.create() as ctx:
        app.state.app_context = ctx
        yield


def create_app() -> FastAPI:
    """Creates and configures the UniLoom FastAPI application."""
    app = FastAPI(
        title="UniLoom API",
        version="1.0.0",
        description="Unified Unity AssetBundle management and inspection API",
        lifespan=_lifespan,
    )

    @app.exception_handler(UniLoomError)
    async def _uniloom_error_handler(_: Request, exc: UniLoomError) -> JSONResponse:
        status_code = ERROR_STATUS_MAP[exc.code]
        log = logger.error if status_code >= 500 else logger.warning
        log("API error [{}] {}: {}", status_code, exc.code.value, exc.message)
        return JSONResponse(status_code=status_code, content=exc.to_dict())

    @app.exception_handler(Exception)
    async def _unexpected_error_handler(_: Request, exc: Exception) -> JSONResponse:
        logger.opt(exception=exc).error("Unhandled API exception")
        return JSONResponse(
            status_code=500,
            content={"code": ErrorCode.INTERNAL_ERROR.value, "message": "Internal server error", "details": {}},
        )

    @app.get("/health", tags=["system"])
    async def health() -> dict[str, str]:
        """Returns a lightweight liveness status response."""
        return {"status": "ok"}

    app.include_router(v1_router)
    return app


def run(host: str = "127.0.0.1", port: int = 7999) -> None:
    """Starts the local UniLoom API server bound to loopback by default."""
    uvicorn.run("uniloom_server.app:create_app", factory=True, host=host, port=port, log_level="info")

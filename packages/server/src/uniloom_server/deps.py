# Copyright (c) 2024-2026, Harry Huang
# @ BSD 3-Clause License
"""FastAPI dependency helpers for accessing `AppContext`."""

from typing import Annotated

from fastapi import Depends, Request
from uniloom_core.context import AppContext


def get_app_context(request: Request) -> AppContext:
    """Extracts the managed `AppContext` instance from FastAPI application state."""
    return request.app.state.app_context


AppCtxDep = Annotated[AppContext, Depends(get_app_context)]

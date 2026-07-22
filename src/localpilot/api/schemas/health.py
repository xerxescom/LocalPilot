"""Schemas for application health checks."""

from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Stable response contract for the application health endpoint."""

    status: Literal["ok"] = "ok"

"""Health check response schemas."""

from typing import Literal

from pydantic import BaseModel


class LivenessResponse(BaseModel):
    """Process liveness response."""

    status: Literal["alive"]


class ReadinessResponse(BaseModel):
    """Database readiness response."""

    status: Literal["ready", "not_ready"]
    database: Literal["connected", "unavailable"]

"""Liveness and readiness endpoints."""

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.health import LivenessResponse, ReadinessResponse

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live", response_model=LivenessResponse, status_code=status.HTTP_200_OK)
def liveness_check() -> LivenessResponse:
    """Confirm FastAPI process is alive without touching PostgreSQL."""
    return LivenessResponse(status="alive")


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={
        status.HTTP_200_OK: {"model": ReadinessResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse},
    },
)
def readiness_check(
    response: Response,
    db: Session = Depends(get_db),  # noqa: B008
) -> ReadinessResponse:
    """Verify PostgreSQL connectivity using the runtime SQLAlchemy session."""
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ReadinessResponse(status="not_ready", database="unavailable")

    response.status_code = status.HTTP_200_OK
    return ReadinessResponse(status="ready", database="connected")

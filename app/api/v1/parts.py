"""Canonical part catalog API endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, require_roles
from app.core.roles import SOURCE_CORRECTION_ROLES
from app.db.session import get_db
from app.models.auth import User
from app.models.parts_vendors import Part
from app.schemas.parts import (
    PartCreateRequest,
    PartListResponse,
    PartResponse,
    PartUpdateRequest,
)
from app.services.part_service import DuplicatePartError, PartNotFoundError, PartService
from app.services.pg_errors import ConcurrentConflictError, UnauthorizedWriteActorError

router = APIRouter(prefix="/parts", tags=["parts"])
_require_writer = require_roles(SOURCE_CORRECTION_ROLES)


@router.post("", response_model=PartResponse, status_code=status.HTTP_201_CREATED)
def create_part(
    payload: PartCreateRequest,
    db: Session = Depends(get_db),  # noqa: B008
    actor: User = Depends(_require_writer),  # noqa: B008
) -> Part:
    """Create a canonical part record and write a PART_CREATED audit entry."""
    try:
        return PartService.create_part(db, payload=payload, actor=actor)
    except UnauthorizedWriteActorError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except (DuplicatePartError, ConcurrentConflictError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get("", response_model=PartListResponse, status_code=status.HTTP_200_OK)
def list_parts(
    part_category: str | None = Query(default=None, min_length=1, max_length=64),
    part_sku: str | None = Query(default=None, min_length=1, max_length=64),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),  # noqa: B008
    _user: User = Depends(get_current_user),  # noqa: B008
) -> PartListResponse:
    """List canonical parts with bounded pagination and optional category/SKU filters."""
    try:
        rows, total = PartService.list_parts(
            db,
            part_category=part_category,
            part_sku=part_sku,
            limit=limit,
            offset=offset,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    return PartListResponse(
        items=[PartResponse.model_validate(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{part_id}", response_model=PartResponse, status_code=status.HTTP_200_OK)
def get_part(
    part_id: uuid.UUID,
    db: Session = Depends(get_db),  # noqa: B008
    _user: User = Depends(get_current_user),  # noqa: B008
) -> Part:
    """Retrieve a part catalog record by UUID."""
    try:
        return PartService.get_part(db, part_id=part_id)
    except PartNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.patch("/{part_id}", response_model=PartResponse, status_code=status.HTTP_200_OK)
def update_part(
    part_id: uuid.UUID,
    payload: PartUpdateRequest,
    db: Session = Depends(get_db),  # noqa: B008
    actor: User = Depends(_require_writer),  # noqa: B008
) -> Part:
    """Update permitted part fields (name and/or compatible_makes_models)."""
    try:
        return PartService.update_part(db, part_id=part_id, payload=payload, actor=actor)
    except UnauthorizedWriteActorError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except PartNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ConcurrentConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

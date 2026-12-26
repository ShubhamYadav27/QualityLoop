"""Supplier vendor catalog API endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, require_roles
from app.core.roles import SOURCE_CORRECTION_ROLES
from app.db.session import get_db
from app.models.auth import User
from app.models.parts_vendors import Vendor
from app.schemas.vendors import (
    VendorCreateRequest,
    VendorListResponse,
    VendorResponse,
    VendorStatus,
    VendorUpdateRequest,
)
from app.services.pg_errors import ConcurrentConflictError, UnauthorizedWriteActorError
from app.services.vendor_service import DuplicateVendorError, VendorNotFoundError, VendorService

router = APIRouter(prefix="/vendors", tags=["vendors"])
_require_writer = require_roles(SOURCE_CORRECTION_ROLES)


@router.post("", response_model=VendorResponse, status_code=status.HTTP_201_CREATED)
def create_vendor(
    payload: VendorCreateRequest,
    db: Session = Depends(get_db),  # noqa: B008
    actor: User = Depends(_require_writer),  # noqa: B008
) -> Vendor:
    """Create a supplier vendor record and write a VENDOR_CREATED audit entry."""
    try:
        return VendorService.create_vendor(db, payload=payload, actor=actor)
    except UnauthorizedWriteActorError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except (DuplicateVendorError, ConcurrentConflictError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get("", response_model=VendorListResponse, status_code=status.HTTP_200_OK)
def list_vendors(
    status_filter: Annotated[VendorStatus | None, Query(alias="status")] = None,
    vendor_code: str | None = Query(default=None, min_length=1, max_length=40),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),  # noqa: B008
    _user: User = Depends(get_current_user),  # noqa: B008
) -> VendorListResponse:
    """List vendors with bounded pagination and optional status/code filters."""
    try:
        rows, total = VendorService.list_vendors(
            db,
            status=status_filter,
            vendor_code=vendor_code,
            limit=limit,
            offset=offset,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    return VendorListResponse(
        items=[VendorResponse.model_validate(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{vendor_id}", response_model=VendorResponse, status_code=status.HTTP_200_OK)
def get_vendor(
    vendor_id: uuid.UUID,
    db: Session = Depends(get_db),  # noqa: B008
    _user: User = Depends(get_current_user),  # noqa: B008
) -> Vendor:
    """Retrieve a vendor by UUID."""
    try:
        return VendorService.get_vendor(db, vendor_id=vendor_id)
    except VendorNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.patch("/{vendor_id}", response_model=VendorResponse, status_code=status.HTTP_200_OK)
def update_vendor(
    vendor_id: uuid.UUID,
    payload: VendorUpdateRequest,
    db: Session = Depends(get_db),  # noqa: B008
    actor: User = Depends(_require_writer),  # noqa: B008
) -> Vendor:
    """Update permitted vendor fields (name and/or status)."""
    try:
        return VendorService.update_vendor(db, vendor_id=vendor_id, payload=payload, actor=actor)
    except UnauthorizedWriteActorError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except VendorNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ConcurrentConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

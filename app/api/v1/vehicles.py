"""Vehicle and vehicle registration-history API endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, require_roles
from app.core.roles import SOURCE_CORRECTION_ROLES
from app.db.session import get_db
from app.models.auth import User
from app.models.vehicles import Vehicle, VehicleRegistrationHistory
from app.schemas.vehicles import (
    VehicleCreateRequest,
    VehicleListResponse,
    VehicleRegistrationCreateRequest,
    VehicleRegistrationHistoryListResponse,
    VehicleRegistrationHistoryResponse,
    VehicleResponse,
)
from app.services.pg_errors import ConcurrentConflictError, UnauthorizedWriteActorError
from app.services.vehicle_service import (
    DuplicateRegistrationError,
    DuplicateVehicleError,
    SameActiveRegistrationError,
    VehicleNotFoundError,
    VehicleService,
)

router = APIRouter(prefix="/vehicles", tags=["vehicles"])
_require_writer = require_roles(SOURCE_CORRECTION_ROLES)


@router.post("", response_model=VehicleResponse, status_code=status.HTTP_201_CREATED)
def create_vehicle(
    payload: VehicleCreateRequest,
    db: Session = Depends(get_db),  # noqa: B008
    actor: User = Depends(_require_writer),  # noqa: B008
) -> Vehicle:
    """Create a vehicle record without an initial registration number."""
    try:
        return VehicleService.create_vehicle(db, payload=payload, actor=actor)
    except UnauthorizedWriteActorError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except (DuplicateVehicleError, ConcurrentConflictError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get("", response_model=VehicleListResponse, status_code=status.HTTP_200_OK)
def list_vehicles(
    vehicle_code: str | None = Query(default=None, min_length=1, max_length=40),
    registration_no: str | None = Query(default=None, min_length=1, max_length=32),
    vin_or_chassis_no: str | None = Query(default=None, min_length=1, max_length=64),
    make: str | None = Query(default=None, min_length=1, max_length=64),
    model: str | None = Query(default=None, min_length=1, max_length=64),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),  # noqa: B008
    _user: User = Depends(get_current_user),  # noqa: B008
) -> VehicleListResponse:
    """List vehicles with bounded pagination and normalized optional filters."""
    try:
        rows, total = VehicleService.list_vehicles(
            db,
            vehicle_code=vehicle_code,
            registration_no=registration_no,
            vin_or_chassis_no=vin_or_chassis_no,
            make=make,
            model=model,
            limit=limit,
            offset=offset,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    return VehicleListResponse(
        items=[VehicleResponse.model_validate(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{vehicle_id}", response_model=VehicleResponse, status_code=status.HTTP_200_OK)
def get_vehicle(
    vehicle_id: uuid.UUID,
    db: Session = Depends(get_db),  # noqa: B008
    _user: User = Depends(get_current_user),  # noqa: B008
) -> Vehicle:
    """Retrieve a vehicle by UUID."""
    try:
        return VehicleService.get_vehicle(db, vehicle_id=vehicle_id)
    except VehicleNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post(
    "/{vehicle_id}/registrations",
    response_model=VehicleRegistrationHistoryResponse,
    status_code=status.HTTP_201_CREATED,
)
def assign_or_replace_registration(
    vehicle_id: uuid.UUID,
    payload: VehicleRegistrationCreateRequest,
    db: Session = Depends(get_db),  # noqa: B008
    actor: User = Depends(_require_writer),  # noqa: B008
) -> VehicleRegistrationHistory:
    """Assign an initial registration or atomically replace the active registration."""
    try:
        return VehicleService.assign_or_replace_registration(
            db,
            vehicle_id=vehicle_id,
            payload=payload,
            actor=actor,
        )
    except UnauthorizedWriteActorError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except VehicleNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (
        SameActiveRegistrationError,
        DuplicateRegistrationError,
        ConcurrentConflictError,
    ) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get(
    "/{vehicle_id}/registrations",
    response_model=VehicleRegistrationHistoryListResponse,
    status_code=status.HTTP_200_OK,
)
def list_vehicle_registrations(
    vehicle_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),  # noqa: B008
    _user: User = Depends(get_current_user),  # noqa: B008
) -> VehicleRegistrationHistoryListResponse:
    """Retrieve historical and current registration records for a vehicle."""
    try:
        rows, total = VehicleService.list_registration_history(
            db,
            vehicle_id=vehicle_id,
            limit=limit,
            offset=offset,
        )
    except VehicleNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return VehicleRegistrationHistoryListResponse(
        items=[VehicleRegistrationHistoryResponse.model_validate(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )

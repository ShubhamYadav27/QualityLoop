"""ADMIN-only user provisioning and lifecycle management routes."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import require_roles
from app.core.roles import UserRole
from app.db.session import get_db
from app.models.auth import User
from app.schemas.users import (
    UserCreateRequest,
    UserListResponse,
    UserResponse,
    UserUpdateRequest,
)
from app.services.user_service import (
    AdminSafetyError,
    DuplicateUserError,
    UnauthorizedActorError,
    UserNotFoundError,
    UserService,
)

router = APIRouter(prefix="/users", tags=["users"])
_require_admin = require_roles((UserRole.ADMIN,))


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreateRequest,
    db: Session = Depends(get_db),  # noqa: B008
    actor: User = Depends(_require_admin),  # noqa: B008
) -> User:
    """Provision a new user account and atomically write a USER_CREATED audit log."""
    try:
        return UserService.create_user(db, payload=payload, actor=actor)
    except UnauthorizedActorError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except DuplicateUserError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.get("", response_model=UserListResponse, status_code=status.HTTP_200_OK)
def list_users(
    role: UserRole | None = None,
    is_active: bool | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),  # noqa: B008
    _actor: User = Depends(_require_admin),  # noqa: B008
) -> UserListResponse:
    """List application users with bounded pagination and optional role/active filters."""
    rows, total = UserService.list_users(
        db,
        role=role,
        is_active=is_active,
        limit=limit,
        offset=offset,
    )
    return UserListResponse(
        items=[UserResponse.model_validate(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{user_id}", response_model=UserResponse, status_code=status.HTTP_200_OK)
def get_user(
    user_id: uuid.UUID,
    db: Session = Depends(get_db),  # noqa: B008
    _actor: User = Depends(_require_admin),  # noqa: B008
) -> User:
    """Retrieve a single application user by UUID."""
    try:
        return UserService.get_user(db, user_id=user_id)
    except UserNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


@router.patch("/{user_id}", response_model=UserResponse, status_code=status.HTTP_200_OK)
def update_user(
    user_id: uuid.UUID,
    payload: UserUpdateRequest,
    db: Session = Depends(get_db),  # noqa: B008
    actor: User = Depends(_require_admin),  # noqa: B008
) -> User:
    """Update a user's role and/or active state under admin-safety locking."""
    try:
        user, _ = UserService.update_user_lifecycle(
            db,
            target_user_id=user_id,
            payload=payload,
            actor=actor,
        )
        return user
    except UnauthorizedActorError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except UserNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except AdminSafetyError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

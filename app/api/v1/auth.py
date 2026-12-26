"""Authentication routes: token issuance and current-user introspection."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.models.auth import User
from app.schemas.auth import AuthenticatedUserResponse, LoginRequest, TokenResponse
from app.services.auth_service import (
    InactiveAccountError,
    InvalidCredentialsError,
    authenticate_user,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse, status_code=status.HTTP_200_OK)
def login(
    payload: LoginRequest,
    db: Session = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> TokenResponse:
    """Authenticate credentials against Argon2id hash and return an HS256 access JWT."""
    try:
        _, token, expires_in = authenticate_user(
            db,
            identifier=payload.identifier,
            password=payload.password,
            settings=settings,
        )
    except InvalidCredentialsError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username/email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except InactiveAccountError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive.",
        ) from exc

    return TokenResponse(access_token=token, expires_in=expires_in)


@router.get(
    "/me",
    response_model=AuthenticatedUserResponse,
    status_code=status.HTTP_200_OK,
)
def read_current_user(
    current_user: User = Depends(get_current_user),  # noqa: B008
) -> User:
    """Return the database-backed profile for the currently authenticated active user."""
    return current_user

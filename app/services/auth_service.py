"""Database-backed credential authentication and access token issuance service."""

from __future__ import annotations

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import (
    create_access_token,
    normalize_identifier,
    verify_dummy_password,
    verify_password,
)
from app.models.auth import User


class InvalidCredentialsError(Exception):
    """Raised when identifier/password authentication fails."""


class InactiveAccountError(Exception):
    """Raised when a valid credential belongs to a deactivated user."""


def authenticate_user(
    db: Session,
    *,
    identifier: str,
    password: str,
    settings: Settings,
) -> tuple[User, str, int]:
    """Authenticate an active user against Argon2id hash and mint a signed HS256 JWT."""
    normalized = normalize_identifier(identifier)
    user = db.execute(
        select(User).where(or_(User.username == normalized, User.email == normalized))
    ).scalar_one_or_none()

    if user is None:
        verify_dummy_password(password)
        raise InvalidCredentialsError("Invalid username/email or password.")

    if not verify_password(password, user.password_hash):
        raise InvalidCredentialsError("Invalid username/email or password.")

    if not user.is_active:
        raise InactiveAccountError("User account is inactive.")

    token, expires_in = create_access_token(user.id, settings)
    return user, token, expires_in

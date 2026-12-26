"""User provisioning and lifecycle management schemas."""

from __future__ import annotations

import re
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.roles import UserRole
from app.core.security import normalize_identifier, validate_password_policy

_USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,63}$")
_EMAIL_RE = re.compile(r"^[^@\s\x00-\x1f]+@[^@\s\x00-\x1f]+\.[^@\s\x00-\x1f]+$")


class UserCreateRequest(BaseModel):
    """ADMIN-only request payload for creating an application user."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(..., min_length=3, max_length=64)
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=12, max_length=128)
    role: UserRole
    is_active: bool = True
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        cleaned = normalize_identifier(value)
        if not _USERNAME_RE.match(cleaned):
            raise ValueError(
                "Username must be 3-64 lowercase alphanumeric characters (plus '.', '_', '-')."
            )
        return cleaned

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        cleaned = normalize_identifier(value)
        if not _EMAIL_RE.match(cleaned):
            raise ValueError("Email must be a valid email address.")
        return cleaned

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        return validate_password_policy(value)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Reason, if provided, must not be blank.")
        return cleaned


class UserUpdateRequest(BaseModel):
    """ADMIN-only request payload for controlled role or active-state changes."""

    model_config = ConfigDict(extra="forbid")

    role: UserRole | None = None
    is_active: bool | None = None
    reason: str = Field(..., min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("A non-blank reason is required for user lifecycle changes.")
        return cleaned

    @model_validator(mode="after")
    def require_at_least_one_mutation(self) -> UserUpdateRequest:
        if self.role is None and self.is_active is None:
            raise ValueError("At least one of 'role' or 'is_active' must be provided.")
        return self


class UserResponse(BaseModel):
    """Public user representation (never includes password_hash)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    username: str
    email: str
    role: UserRole
    is_active: bool
    created_at: datetime


class UserListResponse(BaseModel):
    """Paginated user directory response."""

    items: list[UserResponse]
    total: int
    limit: int
    offset: int

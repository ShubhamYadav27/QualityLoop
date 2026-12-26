"""Authentication request and response schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.roles import UserRole
from app.core.security import normalize_identifier


class LoginRequest(BaseModel):
    """Username-or-email login payload."""

    model_config = ConfigDict(extra="forbid")

    identifier: str = Field(..., min_length=1, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("identifier")
    @classmethod
    def normalize_login_identifier(cls, value: str) -> str:
        cleaned = normalize_identifier(value)
        if not cleaned:
            raise ValueError("Login identifier must not be blank.")
        return cleaned


class TokenResponse(BaseModel):
    """Bearer access token response."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


class AuthenticatedUserResponse(BaseModel):
    """Authenticated principal summary resolved from public.users."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    username: str
    email: str
    role: UserRole
    is_active: bool
    created_at: datetime

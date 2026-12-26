"""Pydantic v2 request and response schemas for supplier vendors."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.normalization import VENDOR_CODE_MAX_LENGTH, clean_nonblank_text, normalize_code

VendorStatus = Literal["ACTIVE", "INACTIVE"]


class VendorCreateRequest(BaseModel):
    """Request payload for creating a part supplier vendor."""

    model_config = ConfigDict(extra="forbid")

    vendor_code: str = Field(..., min_length=1, max_length=VENDOR_CODE_MAX_LENGTH)
    name: str = Field(..., min_length=1, max_length=200)
    status: VendorStatus = "ACTIVE"
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("vendor_code")
    @classmethod
    def validate_vendor_code(cls, value: str) -> str:
        return normalize_code(value, field_label="Vendor code", max_length=VENDOR_CODE_MAX_LENGTH)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return clean_nonblank_text(value, field_label="Vendor name", max_length=200)

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return clean_nonblank_text(value, field_label="Reason", max_length=500)


class VendorUpdateRequest(BaseModel):
    """Request payload for updating mutable vendor attributes (name and/or status)."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=200)
    status: VendorStatus | None = None
    reason: str = Field(..., min_length=1, max_length=500)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return clean_nonblank_text(value, field_label="Vendor name", max_length=200)

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        return clean_nonblank_text(value, field_label="Reason", max_length=500)

    @model_validator(mode="after")
    def require_at_least_one_mutation(self) -> VendorUpdateRequest:
        if self.name is None and self.status is None:
            raise ValueError("At least one of 'name' or 'status' must be provided.")
        return self


class VendorResponse(BaseModel):
    """Public vendor master record representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    vendor_code: str
    name: str
    status: VendorStatus
    created_at: datetime


class VendorListResponse(BaseModel):
    """Paginated vendor catalog response."""

    items: list[VendorResponse]
    total: int
    limit: int
    offset: int

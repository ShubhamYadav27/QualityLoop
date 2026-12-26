"""Pydantic v2 request and response schemas for vehicles and registration history."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.normalization import (
    VEHICLE_CODE_MAX_LENGTH,
    clean_nonblank_text,
    normalize_code,
    parse_registration_no,
    parse_vin_or_chassis,
)


class VehicleCreateRequest(BaseModel):
    """Request payload for creating a vehicle (without initial registration)."""

    model_config = ConfigDict(extra="forbid")

    vehicle_code: str = Field(..., min_length=1, max_length=VEHICLE_CODE_MAX_LENGTH)
    vin_or_chassis_no: str | None = Field(default=None, max_length=64)
    make: str | None = Field(default=None, max_length=64)
    model: str | None = Field(default=None, max_length=64)
    model_year: int | None = Field(default=None, ge=1980, le=2100)
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("vehicle_code")
    @classmethod
    def validate_vehicle_code(cls, value: str) -> str:
        return normalize_code(
            value, field_label="Vehicle code", max_length=VEHICLE_CODE_MAX_LENGTH
        )

    @field_validator("vin_or_chassis_no")
    @classmethod
    def validate_vin_or_chassis(cls, value: str | None) -> str | None:
        if value is None:
            return None
        display, _ = parse_vin_or_chassis(value)
        return display

    @field_validator("make")
    @classmethod
    def validate_make(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return clean_nonblank_text(value, field_label="Make", max_length=64)

    @field_validator("model")
    @classmethod
    def validate_model(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return clean_nonblank_text(value, field_label="Model", max_length=64)

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return clean_nonblank_text(value, field_label="Reason", max_length=500)


class VehicleResponse(BaseModel):
    """Public vehicle representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    vehicle_code: str
    vin_or_chassis_no: str | None
    vin_or_chassis_normalized: str | None
    current_registration_no: str | None
    current_registration_normalized: str | None
    make: str | None
    model: str | None
    model_year: int | None
    created_at: datetime


class VehicleListResponse(BaseModel):
    """Paginated vehicle directory response."""

    items: list[VehicleResponse]
    total: int
    limit: int
    offset: int


class VehicleRegistrationCreateRequest(BaseModel):
    """Request payload for assigning or replacing a vehicle's current registration."""

    model_config = ConfigDict(extra="forbid")

    registration_no: str = Field(..., min_length=1, max_length=32)
    reason: str = Field(..., min_length=1, max_length=500)

    @field_validator("registration_no")
    @classmethod
    def validate_registration_no(cls, value: str) -> str:
        display, _ = parse_registration_no(value)
        return display

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        return clean_nonblank_text(value, field_label="Reason", max_length=500)


class VehicleRegistrationHistoryResponse(BaseModel):
    """Historical or active vehicle registration record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    vehicle_id: uuid.UUID
    registration_no: str
    registration_no_normalized: str
    is_current: bool
    effective_from: datetime
    effective_to: datetime | None
    change_reason: str | None
    recorded_by: uuid.UUID | None
    recorded_at: datetime


class VehicleRegistrationHistoryListResponse(BaseModel):
    """Paginated vehicle registration history response."""

    items: list[VehicleRegistrationHistoryResponse]
    total: int
    limit: int
    offset: int

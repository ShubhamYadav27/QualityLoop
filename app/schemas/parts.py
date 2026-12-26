"""Pydantic v2 request and response schemas for canonical part catalog items."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.normalization import (
    PART_CATEGORY_MAX_LENGTH,
    PART_SKU_MAX_LENGTH,
    clean_nonblank_text,
    normalize_code,
)


class CompatibleMakeModelSchema(BaseModel):
    """Strict make/model compatibility entry stored in parts.compatible_makes_models."""

    model_config = ConfigDict(extra="forbid")

    make: str = Field(..., min_length=1, max_length=64)
    model: str = Field(..., min_length=1, max_length=64)

    @field_validator("make")
    @classmethod
    def validate_make(cls, value: str) -> str:
        return clean_nonblank_text(value, field_label="Make", max_length=64)

    @field_validator("model")
    @classmethod
    def validate_model(cls, value: str) -> str:
        return clean_nonblank_text(value, field_label="Model", max_length=64)


class PartCreateRequest(BaseModel):
    """Request payload for creating a canonical part catalog record."""

    model_config = ConfigDict(extra="forbid")

    part_sku: str = Field(..., min_length=1, max_length=PART_SKU_MAX_LENGTH)
    name: str = Field(..., min_length=1, max_length=200)
    part_category: str = Field(..., min_length=1, max_length=PART_CATEGORY_MAX_LENGTH)
    compatible_makes_models: list[CompatibleMakeModelSchema] | None = None
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("part_sku")
    @classmethod
    def validate_part_sku(cls, value: str) -> str:
        return normalize_code(value, field_label="Part SKU", max_length=PART_SKU_MAX_LENGTH)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return clean_nonblank_text(value, field_label="Part name", max_length=200)

    @field_validator("part_category")
    @classmethod
    def validate_part_category(cls, value: str) -> str:
        return normalize_code(
            value, field_label="Part category", max_length=PART_CATEGORY_MAX_LENGTH
        )

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return clean_nonblank_text(value, field_label="Reason", max_length=500)


class PartUpdateRequest(BaseModel):
    """Request payload for updating mutable part fields (name and/or compatibility)."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=200)
    compatible_makes_models: list[CompatibleMakeModelSchema] | None = None
    reason: str = Field(..., min_length=1, max_length=500)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return clean_nonblank_text(value, field_label="Part name", max_length=200)

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        return clean_nonblank_text(value, field_label="Reason", max_length=500)

    @model_validator(mode="after")
    def require_at_least_one_mutation(self) -> PartUpdateRequest:
        if self.name is None and "compatible_makes_models" not in self.model_fields_set:
            raise ValueError(
                "At least one of 'name' or 'compatible_makes_models' must be provided."
            )
        return self


class PartResponse(BaseModel):
    """Public part catalog representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    part_sku: str
    name: str
    part_category: str
    compatible_makes_models: list[CompatibleMakeModelSchema] | None
    created_at: datetime


class PartListResponse(BaseModel):
    """Paginated part catalog response."""

    items: list[PartResponse]
    total: int
    limit: int
    offset: int

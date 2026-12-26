"""Vehicle identity and historical registration plate models."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin, utc_now


class Vehicle(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Vehicle master entity; UUID is sole immutable identity."""

    __tablename__ = "vehicles"
    __table_args__ = (
        CheckConstraint("model_year IS NULL OR model_year >= 1980", name="ck_vehicles_model_year"),
        Index(
            "ix_vehicles_vin_normalized_unique",
            "vin_or_chassis_normalized",
            unique=True,
            postgresql_where=text("vin_or_chassis_normalized IS NOT NULL"),
        ),
        Index(
            "ix_vehicles_curr_reg_normalized_unique",
            "current_registration_normalized",
            unique=True,
            postgresql_where=text("current_registration_normalized IS NOT NULL"),
        ),
    )

    vehicle_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    vin_or_chassis_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    vin_or_chassis_normalized: Mapped[str | None] = mapped_column(String(64), nullable=True)
    current_registration_no: Mapped[str | None] = mapped_column(String(32), nullable=True)
    current_registration_normalized: Mapped[str | None] = mapped_column(String(32), nullable=True)
    make: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model_year: Mapped[int | None] = mapped_column(Integer, nullable=True)


class VehicleRegistrationHistory(UUIDPrimaryKeyMixin, Base):
    """Historical and active registration numbers per vehicle."""

    __tablename__ = "vehicle_registration_history"
    __table_args__ = (
        CheckConstraint(
            "(is_current = true AND effective_to IS NULL) "
            "OR (is_current = false AND effective_to IS NOT NULL "
            "AND effective_to >= effective_from)",
            name="ck_veh_reg_hist_effective_window",
        ),
        Index(
            "ix_veh_reg_hist_one_current_per_vehicle",
            "vehicle_id",
            unique=True,
            postgresql_where=text("is_current = true"),
        ),
        Index(
            "ix_veh_reg_hist_unique_active_plate",
            "registration_no_normalized",
            unique=True,
            postgresql_where=text("is_current = true"),
        ),
        Index("ix_veh_reg_hist_plate_lookup", "registration_no_normalized", "effective_from"),
    )

    vehicle_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("vehicles.id", name="fk_veh_reg_hist_vehicle_id", ondelete="RESTRICT"),
        nullable=False,
    )
    registration_no: Mapped[str] = mapped_column(String(32), nullable=False)
    registration_no_normalized: Mapped[str] = mapped_column(String(32), nullable=False)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False)
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    effective_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    change_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", name="fk_veh_reg_hist_recorded_by", ondelete="RESTRICT"),
        nullable=True,
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )

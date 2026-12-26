"""Versioned refurbishment job and installed part models."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin


class RefurbRecord(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Versioned vehicle refurbishment job record."""

    __tablename__ = "refurb_records"
    __table_args__ = (
        CheckConstraint("record_version >= 1", name="ck_refurb_records_version_pos"),
        CheckConstraint(
            "superseded_by_id IS NULL OR superseded_by_id <> id",
            name="ck_refurb_records_no_self_supersede",
        ),
        CheckConstraint(
            "(is_current = true AND superseded_by_id IS NULL AND superseded_at IS NULL) "
            "OR (is_current = false AND superseded_by_id IS NOT NULL "
            "AND superseded_at IS NOT NULL)",
            name="ck_refurb_records_current_superseded_pair",
        ),
        CheckConstraint(
            "(record_version = 1 AND correction_reason IS NULL) "
            "OR (record_version >= 2 AND correction_reason IS NOT NULL "
            "AND correction_reason ~ '[^[:space:]]')",
            name="ck_refurb_records_correction_reason",
        ),
        CheckConstraint(
            "completed_at IS NULL OR completed_at >= started_at",
            name="ck_refurb_records_completed_after_started",
        ),
        CheckConstraint(
            "status IN ('IN_PROGRESS', 'COMPLETED', 'CANCELLED')",
            name="ck_refurb_records_status",
        ),
        UniqueConstraint("id", "logical_refurb_id", name="uq_refurb_records_id_logical"),
        UniqueConstraint("superseded_by_id", name="uq_refurb_records_superseded_by_id"),
        UniqueConstraint(
            "logical_refurb_id", "record_version", name="uq_refurb_records_logical_version"
        ),
        ForeignKeyConstraint(
            ["superseded_by_id", "logical_refurb_id"],
            ["refurb_records.id", "refurb_records.logical_refurb_id"],
            name="fk_refurb_records_superseded_by_same_logical",
            ondelete="RESTRICT",
            deferrable=True,
            initially="DEFERRED",
        ),
        Index(
            "ix_refurb_records_one_current_per_logical",
            "logical_refurb_id",
            unique=True,
            postgresql_where=text("is_current = true"),
        ),
        Index(
            "ix_refurb_records_current_code_unique",
            "refurb_code",
            unique=True,
            postgresql_where=text("is_current = true"),
        ),
        Index("ix_refurb_records_vehicle_started", "vehicle_id", "started_at"),
    )

    logical_refurb_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    record_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    superseded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True,
    )
    superseded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    correction_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    refurb_code: Mapped[str] = mapped_column(String(40), nullable=False)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("vehicles.id", name="fk_refurb_records_vehicle_id", ondelete="RESTRICT"),
        nullable=False,
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    facility_code: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)


class RefurbPart(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Versioned installed/removed part record tied to a refurbishment job."""

    __tablename__ = "refurb_parts"
    __table_args__ = (
        CheckConstraint("record_version >= 1", name="ck_refurb_parts_version_pos"),
        CheckConstraint(
            "superseded_by_id IS NULL OR superseded_by_id <> id",
            name="ck_refurb_parts_no_self_supersede",
        ),
        CheckConstraint(
            "(is_current = true AND superseded_by_id IS NULL AND superseded_at IS NULL) "
            "OR (is_current = false AND superseded_by_id IS NOT NULL "
            "AND superseded_at IS NOT NULL)",
            name="ck_refurb_parts_current_superseded_pair",
        ),
        CheckConstraint(
            "(record_version = 1 AND correction_reason IS NULL) "
            "OR (record_version >= 2 AND correction_reason IS NOT NULL "
            "AND correction_reason ~ '[^[:space:]]')",
            name="ck_refurb_parts_correction_reason",
        ),
        CheckConstraint(
            "removed_at IS NULL OR removed_at >= installed_at",
            name="ck_refurb_parts_removed_after_installed",
        ),
        CheckConstraint(
            "(removed_at IS NULL AND removal_reason IS NULL) "
            "OR (removed_at IS NOT NULL AND removal_reason IS NOT NULL "
            "AND removal_reason ~ '[^[:space:]]')",
            name="ck_refurb_parts_removal_consistency",
        ),
        CheckConstraint(
            "serial_no IS NULL OR (length(btrim(serial_no)) > 0 "
            "AND serial_no = upper(btrim(serial_no)) AND serial_no !~ '[[:cntrl:]]')",
            name="ck_refurb_parts_serial_norm",
        ),
        CheckConstraint(
            "batch_no IS NULL OR (length(btrim(batch_no)) > 0 "
            "AND batch_no = upper(btrim(batch_no)) AND batch_no !~ '[[:cntrl:]]')",
            name="ck_refurb_parts_batch_norm",
        ),
        UniqueConstraint(
            "id", "logical_part_install_id", name="uq_refurb_parts_id_logical"
        ),
        UniqueConstraint("superseded_by_id", name="uq_refurb_parts_superseded_by_id"),
        UniqueConstraint(
            "logical_part_install_id",
            "record_version",
            name="uq_refurb_parts_logical_version",
        ),
        ForeignKeyConstraint(
            ["superseded_by_id", "logical_part_install_id"],
            ["refurb_parts.id", "refurb_parts.logical_part_install_id"],
            name="fk_refurb_parts_superseded_by_same_logical",
            ondelete="RESTRICT",
            deferrable=True,
            initially="DEFERRED",
        ),
        Index(
            "ix_refurb_parts_one_current_per_logical",
            "logical_part_install_id",
            unique=True,
            postgresql_where=text("is_current = true"),
        ),
        Index(
            "ix_refurb_parts_active_serial_unique",
            "part_id",
            "serial_no",
            unique=True,
            postgresql_where=text(
                "serial_no IS NOT NULL AND removed_at IS NULL AND is_current = true"
            ),
        ),
        Index(
            "ix_refurb_parts_serial_no",
            "serial_no",
            postgresql_where=text("serial_no IS NOT NULL"),
        ),
        Index(
            "ix_refurb_parts_batch_no",
            "batch_no",
            postgresql_where=text("batch_no IS NOT NULL"),
        ),
        Index("ix_refurb_parts_refurb_category", "refurb_record_id", "part_category"),
        Index("ix_refurb_parts_part_vendor", "part_id", "vendor_id"),
    )

    logical_part_install_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), nullable=False
    )
    record_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    superseded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True,
    )
    superseded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    correction_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    refurb_record_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "refurb_records.id", name="fk_refurb_parts_refurb_record_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    part_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("parts.id", name="fk_refurb_parts_part_id", ondelete="RESTRICT"),
        nullable=False,
    )
    vendor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("vendors.id", name="fk_refurb_parts_vendor_id", ondelete="RESTRICT"),
        nullable=True,
    )
    part_category: Mapped[str] = mapped_column(String(64), nullable=False)
    serial_no: Mapped[str | None] = mapped_column(String(100), nullable=True)
    batch_no: Mapped[str | None] = mapped_column(String(100), nullable=True)
    installed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    removal_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

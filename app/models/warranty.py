"""Versioned warranty claims, service events, and claim evidence models."""

import uuid
from datetime import datetime
from typing import Any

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
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin


class WarrantyClaim(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Versioned warranty claim with mandatory whitespace-safe source_event_id."""

    __tablename__ = "warranty_claims"
    __table_args__ = (
        CheckConstraint("record_version >= 1", name="ck_warranty_claims_version_pos"),
        CheckConstraint(
            "superseded_by_id IS NULL OR superseded_by_id <> id",
            name="ck_warranty_claims_no_self_supersede",
        ),
        CheckConstraint(
            "(is_current = true AND superseded_by_id IS NULL AND superseded_at IS NULL) "
            "OR (is_current = false AND superseded_by_id IS NOT NULL "
            "AND superseded_at IS NOT NULL)",
            name="ck_warranty_claims_current_superseded_pair",
        ),
        CheckConstraint(
            "(record_version = 1 AND correction_reason IS NULL) "
            "OR (record_version >= 2 AND correction_reason IS NOT NULL "
            "AND correction_reason ~ '[^[:space:]]')",
            name="ck_warranty_claims_correction_reason",
        ),
        CheckConstraint(
            "length(source_event_id) BETWEEN 1 AND 128 AND source_event_id !~ '[[:space:]]'",
            name="ck_warranty_claims_source_event_no_ws",
        ),
        CheckConstraint(
            "reported_at >= failure_occurred_at",
            name="ck_warranty_claims_reported_after_failure",
        ),
        CheckConstraint(
            "status IN ('OPEN', 'UNDER_REVIEW', 'CLOSED')",
            name="ck_warranty_claims_status",
        ),
        UniqueConstraint("id", "logical_claim_id", name="uq_warranty_claims_id_logical"),
        UniqueConstraint("superseded_by_id", name="uq_warranty_claims_superseded_by_id"),
        UniqueConstraint(
            "logical_claim_id", "record_version", name="uq_warranty_claims_logical_version"
        ),
        ForeignKeyConstraint(
            ["superseded_by_id", "logical_claim_id"],
            ["warranty_claims.id", "warranty_claims.logical_claim_id"],
            name="fk_warranty_claims_superseded_by_same_logical",
            ondelete="RESTRICT",
            deferrable=True,
            initially="DEFERRED",
        ),
        Index(
            "ix_warranty_claims_one_current_per_logical",
            "logical_claim_id",
            unique=True,
            postgresql_where=text("is_current = true"),
        ),
        Index(
            "ix_warranty_claims_current_source_event_unique",
            "source_event_id",
            unique=True,
            postgresql_where=text("is_current = true"),
        ),
        Index(
            "ix_warranty_claims_current_claim_code_unique",
            "claim_code",
            unique=True,
            postgresql_where=text("is_current = true"),
        ),
        Index("ix_warranty_claims_vehicle_failure", "vehicle_id", "failure_occurred_at"),
        Index("ix_warranty_claims_category_failure", "failure_category", "failure_occurred_at"),
    )

    logical_claim_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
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

    claim_code: Mapped[str] = mapped_column(String(40), nullable=False)
    source_event_id: Mapped[str] = mapped_column(String(128), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("vehicles.id", name="fk_warranty_claims_vehicle_id", ondelete="RESTRICT"),
        nullable=False,
    )
    refurb_record_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "refurb_records.id", name="fk_warranty_claims_refurb_record_id", ondelete="RESTRICT"
        ),
        nullable=True,
    )
    failure_occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    failure_category: Mapped[str] = mapped_column(String(64), nullable=False)
    symptom_summary: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="OPEN")


class ServiceEvent(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Service or inspection event belonging to a warranty claim."""

    __tablename__ = "service_events"
    __table_args__ = (
        CheckConstraint(
            "odometer_km IS NULL OR odometer_km >= 0",
            name="ck_service_events_odometer_nonneg",
        ),
        UniqueConstraint("id", "warranty_claim_id", name="uq_service_events_id_claim"),
        Index("ix_service_events_claim_occurred", "warranty_claim_id", "occurred_at"),
    )

    warranty_claim_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "warranty_claims.id", name="fk_service_events_warranty_claim_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    event_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    odometer_km: Mapped[int | None] = mapped_column(Integer, nullable=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False)


class ClaimEvidence(UUIDPrimaryKeyMixin, Base):
    """Diagnostic evidence item bound to a claim (and optional same-claim service event)."""

    __tablename__ = "claim_evidence"
    __table_args__ = (
        CheckConstraint(
            "target_serial_no IS NULL OR (length(btrim(target_serial_no)) > 0 "
            "AND target_serial_no = upper(btrim(target_serial_no)) "
            "AND target_serial_no !~ '[[:cntrl:]]')",
            name="ck_claim_evidence_serial_norm",
        ),
        CheckConstraint(
            "target_batch_no IS NULL OR (length(btrim(target_batch_no)) > 0 "
            "AND target_batch_no = upper(btrim(target_batch_no)) "
            "AND target_batch_no !~ '[[:cntrl:]]')",
            name="ck_claim_evidence_batch_norm",
        ),
        CheckConstraint(
            "target_part_sku IS NULL OR (length(btrim(target_part_sku)) > 0 "
            "AND target_part_sku = upper(btrim(target_part_sku)) "
            "AND target_part_sku !~ '[[:cntrl:]]')",
            name="ck_claim_evidence_sku_norm",
        ),
        ForeignKeyConstraint(
            ["service_event_id", "warranty_claim_id"],
            ["service_events.id", "service_events.warranty_claim_id"],
            name="fk_claim_evidence_service_event_claim",
            ondelete="RESTRICT",
        ),
        Index("ix_claim_evidence_claim_type", "warranty_claim_id", "evidence_type"),
        Index(
            "ix_claim_evidence_target_serial_no",
            "target_serial_no",
            postgresql_where=text("target_serial_no IS NOT NULL"),
        ),
        Index(
            "ix_claim_evidence_target_batch_no",
            "target_batch_no",
            postgresql_where=text("target_batch_no IS NOT NULL"),
        ),
    )

    warranty_claim_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "warranty_claims.id", name="fk_claim_evidence_claim", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    service_event_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    evidence_type: Mapped[str] = mapped_column(String(40), nullable=False)
    target_part_category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    target_part_sku: Mapped[str | None] = mapped_column(String(64), nullable=True)
    target_serial_no: Mapped[str | None] = mapped_column(String(100), nullable=True)
    target_batch_no: Mapped[str | None] = mapped_column(String(100), nullable=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

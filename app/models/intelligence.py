"""Repeat-failure pattern definitions, runs, immutable snapshots, and evidence models."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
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

from app.db.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin, utc_now


class FailurePattern(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Reusable logical definition of a recurring failure cluster."""

    __tablename__ = "failure_patterns"

    pattern_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    pattern_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    failure_category: Mapped[str] = mapped_column(String(64), nullable=False)
    part_category: Mapped[str] = mapped_column(String(64), nullable=False)
    vehicle_make: Mapped[str | None] = mapped_column(String(64), nullable=True)
    vehicle_model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    grouping_criteria: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)


class PatternDetectionRun(UUIDPrimaryKeyMixin, Base):
    """Append-only execution record for a repeat-failure detection run."""

    __tablename__ = "pattern_detection_runs"
    __table_args__ = (
        CheckConstraint("window_end >= window_start", name="ck_pattern_runs_window"),
        CheckConstraint("min_distinct_vehicles >= 1", name="ck_pattern_runs_min_distinct_vehicles"),
        CheckConstraint("min_total_claims >= 1", name="ck_pattern_runs_min_total_claims"),
    )

    run_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    window_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    min_distinct_vehicles: Mapped[int] = mapped_column(Integer, nullable=False)
    min_total_claims: Mapped[int] = mapped_column(Integer, nullable=False)
    grouping_strategy: Mapped[str] = mapped_column(String(64), nullable=False)
    executed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", name="fk_pattern_runs_executed_by", ondelete="RESTRICT"),
        nullable=True,
    )
    executed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class FailurePatternSnapshot(UUIDPrimaryKeyMixin, Base):
    """Immutable point-in-time pattern count & sample-status snapshot per run."""

    __tablename__ = "failure_pattern_snapshots"
    __table_args__ = (
        CheckConstraint(
            "sample_status IN ('INSUFFICIENT_SAMPLE', 'RECURRING_PATTERN_OBSERVED')",
            name="ck_pattern_snapshots_sample_status",
        ),
        CheckConstraint(
            "distinct_vehicle_count >= 0 AND total_claim_count >= distinct_vehicle_count",
            name="ck_pattern_snapshots_counts",
        ),
        UniqueConstraint(
            "detection_run_id",
            "failure_pattern_id",
            name="uq_pattern_snapshots_run_pattern",
        ),
        Index("ix_pattern_snapshots_pattern_detected", "failure_pattern_id", "detected_at"),
    )

    detection_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "pattern_detection_runs.id",
            name="fk_pattern_snapshots_run_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    failure_pattern_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "failure_patterns.id",
            name="fk_pattern_snapshots_pattern_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    distinct_vehicle_count: Mapped[int] = mapped_column(Integer, nullable=False)
    total_claim_count: Mapped[int] = mapped_column(Integer, nullable=False)
    sample_status: Mapped[str] = mapped_column(String(32), nullable=False)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    window_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class PatternEvidence(UUIDPrimaryKeyMixin, Base):
    """Append-only evidence linking a snapshot to supporting claims and optional links."""

    __tablename__ = "pattern_evidence"
    __table_args__ = (
        ForeignKeyConstraint(
            ["claim_part_link_id", "warranty_claim_id"],
            ["claim_part_links.id", "claim_part_links.warranty_claim_id"],
            name="fk_pattern_evidence_link_claim",
            ondelete="RESTRICT",
        ),
        Index(
            "ix_pattern_evidence_snapshot_claim_link_unique",
            "pattern_snapshot_id",
            "warranty_claim_id",
            "claim_part_link_id",
            unique=True,
            postgresql_where=text("claim_part_link_id IS NOT NULL"),
        ),
        Index(
            "ix_pattern_evidence_snapshot_claim_nolink_unique",
            "pattern_snapshot_id",
            "warranty_claim_id",
            unique=True,
            postgresql_where=text("claim_part_link_id IS NULL"),
        ),
    )

    pattern_snapshot_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "failure_pattern_snapshots.id",
            name="fk_pattern_evidence_snapshot_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    warranty_claim_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "warranty_claims.id", name="fk_pattern_evidence_claim_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    claim_part_link_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    snapshot_note: Mapped[str] = mapped_column(Text, nullable=False)

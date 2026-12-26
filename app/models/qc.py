"""Preventive QC rule header, immutable versions, and human approval models."""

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
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin, utc_now


class QcPreventionRule(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Logical QC rule header referencing its currently active approved version."""

    __tablename__ = "qc_prevention_rules"
    __table_args__ = (
        ForeignKeyConstraint(
            ["current_active_version_id", "id"],
            ["qc_rule_versions.id", "qc_rule_versions.rule_id"],
            name="fk_qc_prevention_rules_active_version_same_rule",
            ondelete="RESTRICT",
            use_alter=True,
        ),
    )

    rule_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    target_part_category: Mapped[str] = mapped_column(String(64), nullable=False)
    target_failure_category: Mapped[str] = mapped_column(String(64), nullable=False)
    current_active_version_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", name="fk_qc_prevention_rules_created_by", ondelete="RESTRICT"),
        nullable=False,
    )


class QcRuleVersion(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Versioned preventive QC rule definition and approval lifecycle state."""

    __tablename__ = "qc_rule_versions"
    __table_args__ = (
        CheckConstraint("version_number >= 1", name="ck_qc_rule_versions_number_pos"),
        CheckConstraint(
            "status IN ('PENDING_REVIEW', 'APPROVED', 'REJECTED', 'RETIRED')",
            name="ck_qc_rule_versions_status",
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_from IS NULL OR effective_to > effective_from",
            name="ck_qc_rule_versions_effective_window",
        ),
        UniqueConstraint("rule_id", "version_number", name="uq_qc_rule_versions_rule_version"),
        UniqueConstraint("id", "rule_id", name="uq_qc_rule_versions_id_rule"),
        Index("ix_qc_rule_versions_status_effective", "status", "effective_from", "effective_to"),
    )

    rule_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "qc_prevention_rules.id", name="fk_qc_rule_versions_rule_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="PENDING_REVIEW")
    check_instruction: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    effective_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    effective_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", name="fk_qc_rule_versions_created_by", ondelete="RESTRICT"),
        nullable=False,
    )


class QcRuleApproval(UUIDPrimaryKeyMixin, Base):
    """Append-only human review decision record for a QC rule version."""

    __tablename__ = "qc_rule_approvals"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('APPROVED', 'REJECTED', 'RETIRED')",
            name="ck_qc_rule_approvals_decision",
        ),
        Index("ix_qc_rule_approvals_version_decided", "rule_version_id", "decided_at"),
    )

    rule_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "qc_rule_versions.id", name="fk_qc_rule_approvals_version_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    reviewer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", name="fk_qc_rule_approvals_reviewer_id", ondelete="RESTRICT"),
        nullable=False,
    )
    decision: Mapped[str] = mapped_column(String(24), nullable=False)
    decision_reason: Mapped[str] = mapped_column(Text, nullable=False)
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )

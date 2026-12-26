"""Explainable part-attribution assessments and candidate link models."""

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
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPrimaryKeyMixin, utc_now


class ClaimAttributionAssessment(UUIDPrimaryKeyMixin, Base):
    """Append-only claim attribution assessment snapshot with non-causation notice."""

    __tablename__ = "claim_attribution_assessments"
    __table_args__ = (
        CheckConstraint(
            "overall_status IN ('ATTRIBUTED_HIGH', 'ATTRIBUTED_NEEDS_REVIEW', "
            "'AMBIGUOUS', 'NO_MATCH', 'INSUFFICIENT_EVIDENCE')",
            name="ck_assessments_overall_status",
        ),
        CheckConstraint(
            "evaluated_parts_count >= 0 AND eligible_candidates_count >= 0 "
            "AND competing_candidates_count >= 0",
            name="ck_assessments_counts_nonneg",
        ),
        CheckConstraint(
            "overall_status <> 'ATTRIBUTED_HIGH' OR ("
            "candidate_evaluation_complete = true "
            "AND eligible_candidates_count = 1 "
            "AND competing_candidates_count = 0 "
            "AND requires_human_review = false)",
            name="ck_assessments_high_prereq",
        ),
        UniqueConstraint(
            "id", "warranty_claim_id", name="uq_claim_attribution_assessments_id_claim"
        ),
        Index("ix_assessments_claim_evaluated_at", "warranty_claim_id", "evaluated_at"),
    )

    warranty_claim_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "warranty_claims.id", name="fk_assessments_warranty_claim_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    overall_status: Mapped[str] = mapped_column(String(32), nullable=False)
    candidate_evaluation_complete: Mapped[bool] = mapped_column(Boolean, nullable=False)
    evaluated_parts_count: Mapped[int] = mapped_column(Integer, nullable=False)
    eligible_candidates_count: Mapped[int] = mapped_column(Integer, nullable=False)
    competing_candidates_count: Mapped[int] = mapped_column(Integer, nullable=False)
    requires_human_review: Mapped[bool] = mapped_column(Boolean, nullable=False)
    evidence_summary: Mapped[str] = mapped_column(Text, nullable=False)
    causal_disclaimer: Mapped[str] = mapped_column(Text, nullable=False)
    evaluated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", name="fk_assessments_evaluated_by", ondelete="RESTRICT"),
        nullable=True,
    )
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    source_cutoff_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class ClaimPartLink(UUIDPrimaryKeyMixin, Base):
    """Append-only candidate/excluded link per assessment and refurbishment part."""

    __tablename__ = "claim_part_links"
    __table_args__ = (
        CheckConstraint(
            "attribution_status IN ('CANDIDATE', 'AMBIGUOUS', 'EXCLUDED_TEMPORAL', "
            "'NO_MATCH', 'INSUFFICIENT_EVIDENCE')",
            name="ck_claim_part_links_attribution_status",
        ),
        CheckConstraint(
            "evidence_strength IN ('SERIAL_EXACT', 'PART_SKU_EXACT', 'BATCH_EXACT', "
            "'CATEGORY_EVIDENCE', 'NONE')",
            name="ck_claim_part_links_evidence_strength",
        ),
        CheckConstraint(
            "compatibility_status IN ('MATCHED', 'INCOMPATIBLE', 'UNKNOWN')",
            name="ck_claim_part_links_compatibility_status",
        ),
        CheckConstraint(
            "(attribution_status IN ('CANDIDATE', 'AMBIGUOUS') "
            "AND confidence_level IS NOT NULL "
            "AND confidence_level IN ('HIGH', 'MEDIUM', 'LOW')) "
            "OR (attribution_status IN ('EXCLUDED_TEMPORAL', 'NO_MATCH', 'INSUFFICIENT_EVIDENCE') "
            "AND confidence_level IS NULL)",
            name="ck_claim_part_links_status_confidence",
        ),
        CheckConstraint(
            "evidence_strength NOT IN ('CATEGORY_EVIDENCE', 'BATCH_EXACT') "
            "OR (requires_human_review = true AND confidence_level IS DISTINCT FROM 'HIGH')",
            name="ck_claim_part_links_category_batch_always_review",
        ),
        CheckConstraint(
            "evidence_strength <> 'NONE' OR ("
            "confidence_level IS DISTINCT FROM 'HIGH' "
            "AND confidence_level IS DISTINCT FROM 'MEDIUM' "
            "AND (attribution_status IN ('EXCLUDED_TEMPORAL', 'NO_MATCH', 'INSUFFICIENT_EVIDENCE') "
            "OR (confidence_level = 'LOW' AND requires_human_review = true)))",
            name="ck_claim_part_links_none_policy",
        ),
        CheckConstraint(
            "attribution_status NOT IN ('AMBIGUOUS', 'NO_MATCH', 'INSUFFICIENT_EVIDENCE') "
            "OR requires_human_review = true",
            name="ck_claim_part_links_non_excluded_review",
        ),
        CheckConstraint(
            "compatibility_status <> 'UNKNOWN' OR ("
            "confidence_level IS DISTINCT FROM 'HIGH' "
            "AND (attribution_status IN ('EXCLUDED_TEMPORAL', 'NO_MATCH', 'INSUFFICIENT_EVIDENCE') "
            "OR requires_human_review = true))",
            name="ck_claim_part_links_unknown_compat_policy",
        ),
        CheckConstraint(
            "compatibility_status <> 'INCOMPATIBLE' OR ("
            "confidence_level IS DISTINCT FROM 'HIGH' "
            "AND confidence_level IS DISTINCT FROM 'MEDIUM' "
            "AND (attribution_status IN ('EXCLUDED_TEMPORAL', 'NO_MATCH', 'INSUFFICIENT_EVIDENCE') "
            "OR (confidence_level = 'LOW' AND requires_human_review = true)))",
            name="ck_claim_part_links_incompatible_policy",
        ),
        CheckConstraint(
            "confidence_level IS DISTINCT FROM 'HIGH' OR ("
            "attribution_status = 'CANDIDATE' "
            "AND evidence_strength IN ('SERIAL_EXACT', 'PART_SKU_EXACT') "
            "AND compatibility_status = 'MATCHED' "
            "AND is_competing_candidate = false "
            "AND requires_human_review = false)",
            name="ck_claim_part_links_high_requirements",
        ),
        UniqueConstraint("id", "warranty_claim_id", name="uq_claim_part_links_id_claim"),
        UniqueConstraint(
            "assessment_id", "refurb_part_id", name="uq_claim_part_links_assessment_part"
        ),
        ForeignKeyConstraint(
            ["assessment_id", "warranty_claim_id"],
            ["claim_attribution_assessments.id", "claim_attribution_assessments.warranty_claim_id"],
            name="fk_claim_part_links_assessment_claim",
            ondelete="RESTRICT",
        ),
        Index("ix_claim_part_links_claim_status", "warranty_claim_id", "attribution_status"),
    )

    assessment_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    warranty_claim_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("warranty_claims.id", name="fk_claim_part_links_claim", ondelete="RESTRICT"),
        nullable=False,
    )
    refurb_part_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("refurb_parts.id", name="fk_claim_part_links_refurb_part", ondelete="RESTRICT"),
        nullable=False,
    )
    attribution_status: Mapped[str] = mapped_column(String(32), nullable=False)
    confidence_level: Mapped[str | None] = mapped_column(String(16), nullable=True)
    evidence_strength: Mapped[str] = mapped_column(String(24), nullable=False)
    compatibility_status: Mapped[str] = mapped_column(String(16), nullable=False)
    is_competing_candidate: Mapped[bool] = mapped_column(Boolean, nullable=False)
    vendor_identified: Mapped[bool] = mapped_column(Boolean, nullable=False)
    requires_human_review: Mapped[bool] = mapped_column(Boolean, nullable=False)
    matching_criteria: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)

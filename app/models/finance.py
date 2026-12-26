"""Financial cost entry model enforcing NULL-vs-zero INR semantics."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Numeric, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPrimaryKeyMixin, utc_now


class CostEntry(UUIDPrimaryKeyMixin, Base):
    """Warranty/service cost record in INR distinguishing KNOWN vs MISSING/PENDING."""

    __tablename__ = "cost_entries"
    __table_args__ = (
        CheckConstraint("currency = 'INR'", name="ck_cost_entries_currency_inr"),
        CheckConstraint(
            "cost_status IN ('KNOWN', 'MISSING', 'PENDING_ASSESSMENT')",
            name="ck_cost_entries_cost_status",
        ),
        CheckConstraint(
            "(cost_status = 'KNOWN' AND amount_inr IS NOT NULL AND amount_inr >= 0) "
            "OR (cost_status IN ('MISSING', 'PENDING_ASSESSMENT') AND amount_inr IS NULL)",
            name="ck_cost_entries_status_amount",
        ),
        Index("ix_cost_entries_claim_status", "warranty_claim_id", "cost_status"),
    )

    warranty_claim_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("warranty_claims.id", name="fk_cost_entries_claim_id", ondelete="RESTRICT"),
        nullable=False,
    )
    service_event_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "service_events.id", name="fk_cost_entries_service_event_id", ondelete="RESTRICT"
        ),
        nullable=True,
    )
    cost_type: Mapped[str] = mapped_column(String(40), nullable=False)
    cost_status: Mapped[str] = mapped_column(String(24), nullable=False)
    amount_inr: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

"""Part catalog and vendor supplier models."""

from typing import Any

from sqlalchemy import CheckConstraint, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin


class Vendor(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Part supplier master record."""

    __tablename__ = "vendors"
    __table_args__ = (
        CheckConstraint("status IN ('ACTIVE', 'INACTIVE')", name="ck_vendors_status"),
    )

    vendor_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="ACTIVE")


class Part(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Canonical part catalog record."""

    __tablename__ = "parts"
    __table_args__ = (Index("ix_parts_part_category", "part_category"),)

    part_sku: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    part_category: Mapped[str] = mapped_column(String(64), nullable=False)
    compatible_makes_models: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSONB, nullable=True
    )

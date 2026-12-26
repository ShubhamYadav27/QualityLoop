"""Supplier vendor CRUD and transactional audit service."""

from __future__ import annotations

import logging
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.core.normalization import VENDOR_CODE_MAX_LENGTH, normalize_code
from app.models.auth import User
from app.models.parts_vendors import Vendor
from app.schemas.vendors import VendorCreateRequest, VendorStatus, VendorUpdateRequest
from app.services.audit_service import AuditService
from app.services.pg_errors import (
    ConcurrentConflictError,
    extract_pg_error_info,
    is_deadlock_error,
    lock_and_verify_write_actor,
)

logger = logging.getLogger(__name__)


class VendorNotFoundError(Exception):
    """Raised when a vendor UUID does not exist."""


class DuplicateVendorError(Exception):
    """Raised when vendor_code violates uniqueness."""


def _vendor_snapshot(vendor: Vendor) -> dict[str, Any]:
    return {
        "id": str(vendor.id),
        "vendor_code": vendor.vendor_code,
        "name": vendor.name,
        "status": vendor.status,
    }


class VendorService:
    """Service layer for vendor master records and atomic audit persistence."""

    @staticmethod
    def create_vendor(
        db: Session,
        *,
        payload: VendorCreateRequest,
        actor: User,
    ) -> Vendor:
        """Create a vendor and record VENDOR_CREATED in the same transaction."""
        try:
            locked_actor = lock_and_verify_write_actor(db, actor)
            normalized_code = normalize_code(
                payload.vendor_code,
                field_label="Vendor code",
                max_length=VENDOR_CODE_MAX_LENGTH,
            )
            vendor = Vendor(
                vendor_code=normalized_code,
                name=payload.name,
                status=payload.status,
            )
            db.add(vendor)
            db.flush()

            AuditService.record_event(
                db,
                actor=locked_actor,
                action="VENDOR_CREATED",
                entity_type="vendor",
                entity_id=vendor.id,
                reason=payload.reason or "Created vendor record",
                before_state=None,
                after_state=_vendor_snapshot(vendor),
            )
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            sqlstate, constraint_name = extract_pg_error_info(exc)
            if sqlstate == "23505" and constraint_name == "uq_vendors_vendor_code":
                raise DuplicateVendorError("Vendor code is already registered.") from exc
            raise
        except DBAPIError as exc:
            db.rollback()
            if is_deadlock_error(exc):
                logger.warning("Deadlock detected during create_vendor")
                raise ConcurrentConflictError(
                    "Concurrent update conflict; please retry the request."
                ) from exc
            raise
        except Exception:
            db.rollback()
            raise

        db.refresh(vendor)
        return vendor

    @staticmethod
    def list_vendors(
        db: Session,
        *,
        status: VendorStatus | None = None,
        vendor_code: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Vendor], int]:
        """List vendors ordered newest-first with optional status and code filters."""
        filters = []
        if status is not None:
            filters.append(Vendor.status == status)
        if vendor_code is not None:
            filters.append(
                Vendor.vendor_code
                == normalize_code(
                    vendor_code,
                    field_label="Vendor code",
                    max_length=VENDOR_CODE_MAX_LENGTH,
                )
            )

        total_stmt = select(func.count()).select_from(Vendor)
        rows_stmt = select(Vendor)
        for cond in filters:
            total_stmt = total_stmt.where(cond)
            rows_stmt = rows_stmt.where(cond)

        total = int(db.execute(total_stmt).scalar_one())
        rows = list(
            db.execute(
                rows_stmt.order_by(Vendor.created_at.desc(), Vendor.id.desc())
                .limit(limit)
                .offset(offset)
            )
            .scalars()
            .all()
        )
        return rows, total

    @staticmethod
    def get_vendor(db: Session, *, vendor_id: uuid.UUID) -> Vendor:
        """Retrieve a vendor by UUID or raise VendorNotFoundError."""
        vendor = db.execute(select(Vendor).where(Vendor.id == vendor_id)).scalar_one_or_none()
        if vendor is None:
            raise VendorNotFoundError("Vendor not found.")
        return vendor

    @staticmethod
    def update_vendor(
        db: Session,
        *,
        vendor_id: uuid.UUID,
        payload: VendorUpdateRequest,
        actor: User,
    ) -> Vendor:
        """Update permitted vendor fields (name and/or status) atomically with audit."""
        try:
            locked_actor = lock_and_verify_write_actor(db, actor)
            vendor = db.execute(
                select(Vendor)
                .where(Vendor.id == vendor_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            ).scalar_one_or_none()
            if vendor is None:
                db.rollback()
                raise VendorNotFoundError("Vendor not found.")

            next_name = payload.name if payload.name is not None else vendor.name
            next_status = payload.status if payload.status is not None else vendor.status
            if next_name == vendor.name and next_status == vendor.status:
                db.rollback()
                return vendor

            before_state = _vendor_snapshot(vendor)
            vendor.name = next_name
            vendor.status = next_status
            after_state = _vendor_snapshot(vendor)

            db.flush()
            AuditService.record_event(
                db,
                actor=locked_actor,
                action="VENDOR_UPDATED",
                entity_type="vendor",
                entity_id=vendor.id,
                reason=payload.reason,
                before_state=before_state,
                after_state=after_state,
            )
            db.commit()
        except DBAPIError as exc:
            db.rollback()
            if is_deadlock_error(exc):
                logger.warning("Deadlock detected during update_vendor for vendor_id=%s", vendor_id)
                raise ConcurrentConflictError(
                    "Concurrent update conflict; please retry the request."
                ) from exc
            raise
        except Exception:
            db.rollback()
            raise

        db.refresh(vendor)
        return vendor

"""Canonical part catalog CRUD and transactional audit service."""

from __future__ import annotations

import logging
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.core.normalization import (
    PART_CATEGORY_MAX_LENGTH,
    PART_SKU_MAX_LENGTH,
    normalize_code,
)
from app.models.auth import User
from app.models.parts_vendors import Part
from app.schemas.parts import PartCreateRequest, PartUpdateRequest
from app.services.audit_service import AuditService
from app.services.pg_errors import (
    ConcurrentConflictError,
    extract_pg_error_info,
    is_deadlock_error,
    lock_and_verify_write_actor,
)

logger = logging.getLogger(__name__)


class PartNotFoundError(Exception):
    """Raised when a part UUID does not exist."""


class DuplicatePartError(Exception):
    """Raised when part_sku violates uniqueness."""


def _part_snapshot(part: Part) -> dict[str, Any]:
    return {
        "id": str(part.id),
        "part_sku": part.part_sku,
        "name": part.name,
        "part_category": part.part_category,
        "compatible_makes_models": part.compatible_makes_models,
    }


class PartService:
    """Service layer for part catalog CRUD and atomic audit persistence."""

    @staticmethod
    def create_part(
        db: Session,
        *,
        payload: PartCreateRequest,
        actor: User,
    ) -> Part:
        """Create a canonical part record and atomically write PART_CREATED audit log."""
        try:
            locked_actor = lock_and_verify_write_actor(db, actor)
            normalized_sku = normalize_code(
                payload.part_sku,
                field_label="Part SKU",
                max_length=PART_SKU_MAX_LENGTH,
            )
            normalized_category = normalize_code(
                payload.part_category,
                field_label="Part category",
                max_length=PART_CATEGORY_MAX_LENGTH,
            )
            compat_json: list[dict[str, Any]] | None = (
                [entry.model_dump() for entry in payload.compatible_makes_models]
                if payload.compatible_makes_models is not None
                else None
            )

            part = Part(
                part_sku=normalized_sku,
                name=payload.name,
                part_category=normalized_category,
                compatible_makes_models=compat_json,
            )
            db.add(part)
            db.flush()

            AuditService.record_event(
                db,
                actor=locked_actor,
                action="PART_CREATED",
                entity_type="part",
                entity_id=part.id,
                reason=payload.reason or "Created part catalog record",
                before_state=None,
                after_state=_part_snapshot(part),
            )
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            sqlstate, constraint_name = extract_pg_error_info(exc)
            if sqlstate == "23505" and constraint_name == "uq_parts_part_sku":
                raise DuplicatePartError("Part SKU is already registered.") from exc
            raise
        except DBAPIError as exc:
            db.rollback()
            if is_deadlock_error(exc):
                logger.warning("Deadlock detected during create_part")
                raise ConcurrentConflictError(
                    "Concurrent update conflict; please retry the request."
                ) from exc
            raise
        except Exception:
            db.rollback()
            raise

        db.refresh(part)
        return part

    @staticmethod
    def list_parts(
        db: Session,
        *,
        part_category: str | None = None,
        part_sku: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Part], int]:
        """List parts ordered newest-first with optional category and SKU filters."""
        filters = []
        if part_category is not None:
            filters.append(
                Part.part_category
                == normalize_code(
                    part_category,
                    field_label="Part category",
                    max_length=PART_CATEGORY_MAX_LENGTH,
                )
            )
        if part_sku is not None:
            filters.append(
                Part.part_sku
                == normalize_code(
                    part_sku,
                    field_label="Part SKU",
                    max_length=PART_SKU_MAX_LENGTH,
                )
            )

        total_stmt = select(func.count()).select_from(Part)
        rows_stmt = select(Part)
        for cond in filters:
            total_stmt = total_stmt.where(cond)
            rows_stmt = rows_stmt.where(cond)

        total = int(db.execute(total_stmt).scalar_one())
        rows = list(
            db.execute(
                rows_stmt.order_by(Part.created_at.desc(), Part.id.desc())
                .limit(limit)
                .offset(offset)
            )
            .scalars()
            .all()
        )
        return rows, total

    @staticmethod
    def get_part(db: Session, *, part_id: uuid.UUID) -> Part:
        """Retrieve a part by UUID or raise PartNotFoundError."""
        part = db.execute(select(Part).where(Part.id == part_id)).scalar_one_or_none()
        if part is None:
            raise PartNotFoundError("Part not found.")
        return part

    @staticmethod
    def update_part(
        db: Session,
        *,
        part_id: uuid.UUID,
        payload: PartUpdateRequest,
        actor: User,
    ) -> Part:
        """Update permitted part fields (name and/or compatibility) atomically with audit."""
        try:
            locked_actor = lock_and_verify_write_actor(db, actor)
            part = db.execute(
                select(Part)
                .where(Part.id == part_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            ).scalar_one_or_none()
            if part is None:
                db.rollback()
                raise PartNotFoundError("Part not found.")

            next_name = payload.name if payload.name is not None else part.name
            if "compatible_makes_models" in payload.model_fields_set:
                next_compat: list[dict[str, Any]] | None = (
                    [entry.model_dump() for entry in payload.compatible_makes_models]
                    if payload.compatible_makes_models is not None
                    else None
                )
            else:
                next_compat = part.compatible_makes_models

            if next_name == part.name and next_compat == part.compatible_makes_models:
                db.rollback()
                return part

            before_state = _part_snapshot(part)
            part.name = next_name
            part.compatible_makes_models = next_compat
            after_state = _part_snapshot(part)

            db.flush()
            AuditService.record_event(
                db,
                actor=locked_actor,
                action="PART_UPDATED",
                entity_type="part",
                entity_id=part.id,
                reason=payload.reason,
                before_state=before_state,
                after_state=after_state,
            )
            db.commit()
        except DBAPIError as exc:
            db.rollback()
            if is_deadlock_error(exc):
                logger.warning("Deadlock detected during update_part for part_id=%s", part_id)
                raise ConcurrentConflictError(
                    "Concurrent update conflict; please retry the request."
                ) from exc
            raise
        except Exception:
            db.rollback()
            raise

        db.refresh(part)
        return part

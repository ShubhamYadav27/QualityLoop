"""Vehicle and registration-history transactional services."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.core.normalization import (
    VEHICLE_CODE_MAX_LENGTH,
    clean_nonblank_text,
    normalize_code,
    normalize_registration_no,
    normalize_vin_or_chassis,
    parse_registration_no,
    parse_vin_or_chassis,
)
from app.models.auth import User
from app.models.vehicles import Vehicle, VehicleRegistrationHistory
from app.schemas.vehicles import VehicleCreateRequest, VehicleRegistrationCreateRequest
from app.services.audit_service import AuditService
from app.services.pg_errors import (
    ConcurrentConflictError,
    extract_pg_error_info,
    is_deadlock_error,
    lock_and_verify_write_actor,
)

logger = logging.getLogger(__name__)

_REGISTRATION_UNIQUE_INDEXES: frozenset[str] = frozenset(
    {
        "ix_veh_reg_hist_unique_active_plate",
        "ix_vehicles_curr_reg_normalized_unique",
    }
)


class VehicleNotFoundError(Exception):
    """Raised when a target vehicle UUID does not exist."""


class DuplicateVehicleError(Exception):
    """Raised when vehicle_code or normalized VIN violates uniqueness."""


class DuplicateRegistrationError(Exception):
    """Raised when a normalized plate is already active on another vehicle."""


class SameActiveRegistrationError(Exception):
    """Raised when the requested plate is already active on the same vehicle."""


def _vehicle_snapshot(vehicle: Vehicle) -> dict[str, Any]:
    return {
        "id": str(vehicle.id),
        "vehicle_code": vehicle.vehicle_code,
        "vin_or_chassis_no": vehicle.vin_or_chassis_no,
        "vin_or_chassis_normalized": vehicle.vin_or_chassis_normalized,
        "current_registration_no": vehicle.current_registration_no,
        "current_registration_normalized": vehicle.current_registration_normalized,
        "make": vehicle.make,
        "model": vehicle.model,
        "model_year": vehicle.model_year,
    }


def _registration_snapshot(row: VehicleRegistrationHistory) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "vehicle_id": str(row.vehicle_id),
        "registration_no": row.registration_no,
        "registration_no_normalized": row.registration_no_normalized,
        "is_current": row.is_current,
        "effective_from": row.effective_from.isoformat(),
        "effective_to": row.effective_to.isoformat() if row.effective_to is not None else None,
    }


class VehicleService:
    """Service layer for vehicle CRUD and atomic registration-history lifecycle."""

    @staticmethod
    def create_vehicle(
        db: Session,
        *,
        payload: VehicleCreateRequest,
        actor: User,
    ) -> Vehicle:
        """Create a vehicle (without initial registration) and write VEHICLE_CREATED audit log."""
        try:
            locked_actor = lock_and_verify_write_actor(db, actor)
            normalized_code = normalize_code(
                payload.vehicle_code,
                field_label="Vehicle code",
                max_length=VEHICLE_CODE_MAX_LENGTH,
            )
            vin_display: str | None = None
            vin_normalized: str | None = None
            if payload.vin_or_chassis_no is not None:
                vin_display, vin_normalized = parse_vin_or_chassis(payload.vin_or_chassis_no)

            vehicle = Vehicle(
                vehicle_code=normalized_code,
                vin_or_chassis_no=vin_display,
                vin_or_chassis_normalized=vin_normalized,
                current_registration_no=None,
                current_registration_normalized=None,
                make=payload.make,
                model=payload.model,
                model_year=payload.model_year,
            )
            db.add(vehicle)
            db.flush()

            AuditService.record_event(
                db,
                actor=locked_actor,
                action="VEHICLE_CREATED",
                entity_type="vehicle",
                entity_id=vehicle.id,
                reason=payload.reason or "Created vehicle record",
                before_state=None,
                after_state=_vehicle_snapshot(vehicle),
            )
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            sqlstate, constraint_name = extract_pg_error_info(exc)
            if sqlstate == "23505":
                if constraint_name == "uq_vehicles_vehicle_code":
                    raise DuplicateVehicleError("Vehicle code is already registered.") from exc
                if constraint_name == "ix_vehicles_vin_normalized_unique":
                    raise DuplicateVehicleError(
                        "VIN/chassis identifier is already registered."
                    ) from exc
                if constraint_name == "ix_vehicles_curr_reg_normalized_unique":
                    raise DuplicateVehicleError(
                        "Registration number is already active on another vehicle."
                    ) from exc
            raise
        except DBAPIError as exc:
            db.rollback()
            if is_deadlock_error(exc):
                logger.warning("Deadlock detected during create_vehicle", exc_info=False)
                raise ConcurrentConflictError(
                    "Concurrent update conflict; please retry the request."
                ) from exc
            raise
        except Exception:
            db.rollback()
            raise

        db.refresh(vehicle)
        return vehicle

    @staticmethod
    def list_vehicles(
        db: Session,
        *,
        vehicle_code: str | None = None,
        registration_no: str | None = None,
        vin_or_chassis_no: str | None = None,
        make: str | None = None,
        model: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Vehicle], int]:
        """List vehicles with deterministic ordering and optional normalized filters."""
        filters = []
        if vehicle_code is not None:
            filters.append(
                Vehicle.vehicle_code
                == normalize_code(
                    vehicle_code,
                    field_label="Vehicle code",
                    max_length=VEHICLE_CODE_MAX_LENGTH,
                )
            )
        if registration_no is not None:
            filters.append(
                Vehicle.current_registration_normalized
                == normalize_registration_no(registration_no)
            )
        if vin_or_chassis_no is not None:
            filters.append(
                Vehicle.vin_or_chassis_normalized == normalize_vin_or_chassis(vin_or_chassis_no)
            )
        if make is not None:
            cleaned_make = clean_nonblank_text(make, field_label="Make", max_length=64)
            filters.append(func.lower(Vehicle.make) == cleaned_make.lower())
        if model is not None:
            cleaned_model = clean_nonblank_text(model, field_label="Model", max_length=64)
            filters.append(func.lower(Vehicle.model) == cleaned_model.lower())

        total_stmt = select(func.count()).select_from(Vehicle)
        rows_stmt = select(Vehicle)
        for cond in filters:
            total_stmt = total_stmt.where(cond)
            rows_stmt = rows_stmt.where(cond)

        total = int(db.execute(total_stmt).scalar_one())
        rows = list(
            db.execute(
                rows_stmt.order_by(Vehicle.created_at.desc(), Vehicle.id.desc())
                .limit(limit)
                .offset(offset)
            )
            .scalars()
            .all()
        )
        return rows, total

    @staticmethod
    def get_vehicle(db: Session, *, vehicle_id: uuid.UUID) -> Vehicle:
        """Retrieve a vehicle by UUID or raise VehicleNotFoundError."""
        vehicle = db.execute(select(Vehicle).where(Vehicle.id == vehicle_id)).scalar_one_or_none()
        if vehicle is None:
            raise VehicleNotFoundError("Vehicle not found.")
        return vehicle

    @staticmethod
    def list_registration_history(
        db: Session,
        *,
        vehicle_id: uuid.UUID,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[VehicleRegistrationHistory], int]:
        """List registration history for a vehicle ordered newest-effective first."""
        VehicleService.get_vehicle(db, vehicle_id=vehicle_id)

        total_stmt = (
            select(func.count())
            .select_from(VehicleRegistrationHistory)
            .where(VehicleRegistrationHistory.vehicle_id == vehicle_id)
        )
        rows_stmt = (
            select(VehicleRegistrationHistory)
            .where(VehicleRegistrationHistory.vehicle_id == vehicle_id)
            .order_by(
                VehicleRegistrationHistory.effective_from.desc(),
                VehicleRegistrationHistory.recorded_at.desc(),
                VehicleRegistrationHistory.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )
        total = int(db.execute(total_stmt).scalar_one())
        rows = list(db.execute(rows_stmt).scalars().all())
        return rows, total

    @staticmethod
    def assign_or_replace_registration(
        db: Session,
        *,
        vehicle_id: uuid.UUID,
        payload: VehicleRegistrationCreateRequest,
        actor: User,
    ) -> VehicleRegistrationHistory:
        """Atomically assign initial or replacement registration under strict lock order."""
        try:
            # 1-3. Lock actor FOR SHARE inside the transaction and revalidate authorization.
            locked_actor = lock_and_verify_write_actor(db, actor)

            # 4. Lock target vehicle row FOR UPDATE to serialize same-vehicle updates.
            vehicle = db.execute(
                select(Vehicle)
                .where(Vehicle.id == vehicle_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            ).scalar_one_or_none()
            if vehicle is None:
                db.rollback()
                raise VehicleNotFoundError("Vehicle not found.")

            # 5. Read current active registration history row.
            active = db.execute(
                select(VehicleRegistrationHistory)
                .where(
                    VehicleRegistrationHistory.vehicle_id == vehicle.id,
                    VehicleRegistrationHistory.is_current.is_(True),
                )
                .execution_options(populate_existing=True)
            ).scalar_one_or_none()

            # 6. Compute canonical plate server-side.
            display_plate, normalized_plate = parse_registration_no(payload.registration_no)
            cleaned_reason = clean_nonblank_text(
                payload.reason, field_label="Reason", max_length=500
            )

            # 7. Check same-vehicle same-active-plate no-op conflict before any write/audit.
            if active is not None and active.registration_no_normalized == normalized_plate:
                db.rollback()
                raise SameActiveRegistrationError(
                    "Registration number is already active on this vehicle."
                )

            # 8. Obtain PostgreSQL UTC timestamp strictly > previous effective_from.
            if active is None:
                effective_ts: datetime = db.execute(select(func.clock_timestamp())).scalar_one()
                before_state: dict[str, Any] | None = None
                action = "VEHICLE_REGISTRATION_ASSIGNED"
            else:
                effective_ts = db.execute(
                    text("SELECT GREATEST(clock_timestamp(), :prev_ts + interval '1 microsecond')"),
                    {"prev_ts": active.effective_from},
                ).scalar_one()

                # 9-10. Close previous active row and flush so partial unique indexes clear.
                active.is_current = False
                active.effective_to = effective_ts
                db.flush()
                before_state = _registration_snapshot(active)
                action = "VEHICLE_REGISTRATION_REPLACED"

            # 11-12. Insert new active history row and flush.
            new_history = VehicleRegistrationHistory(
                vehicle_id=vehicle.id,
                registration_no=display_plate,
                registration_no_normalized=normalized_plate,
                is_current=True,
                effective_from=effective_ts,
                effective_to=None,
                change_reason=cleaned_reason,
                recorded_by=locked_actor.id,
                recorded_at=effective_ts,
            )
            db.add(new_history)
            db.flush()

            # 13-14. Update vehicle current-registration cache in the same transaction.
            vehicle.current_registration_no = display_plate
            vehicle.current_registration_normalized = normalized_plate
            db.flush()

            # 15-16. Record atomic audit log and commit once.
            AuditService.record_event(
                db,
                actor=locked_actor,
                action=action,
                entity_type="vehicle_registration",
                entity_id=new_history.id,
                reason=cleaned_reason,
                before_state=before_state,
                after_state=_registration_snapshot(new_history),
            )
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            sqlstate, constraint_name = extract_pg_error_info(exc)
            if sqlstate == "23505" and constraint_name in _REGISTRATION_UNIQUE_INDEXES:
                logger.warning(
                    "Registration uniqueness conflict on constraint=%s for vehicle_id=%s",
                    constraint_name,
                    vehicle_id,
                )
                raise DuplicateRegistrationError(
                    "Registration number is already active on another vehicle."
                ) from exc
            raise
        except DBAPIError as exc:
            db.rollback()
            if is_deadlock_error(exc):
                logger.warning(
                    "Deadlock detected during registration update for vehicle_id=%s",
                    vehicle_id,
                )
                raise ConcurrentConflictError(
                    "Concurrent update conflict; please retry the request."
                ) from exc
            raise
        except Exception:
            db.rollback()
            raise

        db.refresh(new_history)
        return new_history

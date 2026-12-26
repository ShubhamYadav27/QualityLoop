"""User provisioning and concurrency-safe ADMIN lifecycle management service."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.roles import UserRole
from app.core.security import hash_password
from app.models.auth import User
from app.schemas.users import UserCreateRequest, UserUpdateRequest
from app.services.audit_service import AuditService


class DuplicateUserError(Exception):
    """Raised when normalized username or email violates uniqueness."""


class UserNotFoundError(Exception):
    """Raised when a requested user UUID does not exist."""


class AdminSafetyError(Exception):
    """Raised when an operation would cause self-lockout or remove the last active ADMIN."""


class UnauthorizedActorError(Exception):
    """Raised when the acting user is no longer active or no longer holds ADMIN role."""


def _user_audit_snapshot(user: User) -> dict[str, Any]:
    """Return a non-secret JSONB audit snapshot for a User record."""
    return {
        "id": str(user.id),
        "username": user.username,
        "email": user.email,
        "role": user.role,
        "is_active": user.is_active,
    }


def _is_unique_violation(exc: IntegrityError) -> bool:
    return getattr(exc.orig, "sqlstate", None) == "23505"


class UserService:
    """Service layer for ADMIN user management and atomic audit persistence."""

    @staticmethod
    def create_user(
        db: Session,
        *,
        payload: UserCreateRequest,
        actor: User | None,
        system_actor_role: str | None = None,
    ) -> User:
        """Create a new User with Argon2id hash and atomic USER_CREATED audit log."""
        try:
            audit_actor: User | None = None
            if actor is not None:
                # Lock actor row FOR SHARE inside the write transaction so a concurrent
                # demotion/deactivation blocks or invalidates stale pre-lock actor state,
                # while concurrent create_user calls by the same ADMIN do not serialize.
                locked_actor = db.execute(
                    select(User)
                    .where(User.id == actor.id)
                    .with_for_update(read=True)
                    .execution_options(populate_existing=True)
                ).scalar_one_or_none()
                if (
                    locked_actor is None
                    or not locked_actor.is_active
                    or locked_actor.role != UserRole.ADMIN.value
                ):
                    raise UnauthorizedActorError(
                        "Actor account is no longer active or authorized for user management."
                    )
                audit_actor = locked_actor

            user = User(
                username=payload.username,
                email=payload.email,
                password_hash=hash_password(payload.password),
                role=payload.role.value,
                is_active=payload.is_active,
            )
            db.add(user)
            db.flush()
            AuditService.record_event(
                db,
                actor=audit_actor,
                system_actor_role=system_actor_role,
                action="USER_CREATED",
                entity_type="user",
                entity_id=user.id,
                reason=payload.reason or "Administrator created user account",
                before_state=None,
                after_state=_user_audit_snapshot(user),
            )
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            if _is_unique_violation(exc):
                raise DuplicateUserError("Username or email is already registered.") from exc
            raise
        except Exception:
            db.rollback()
            raise

        db.refresh(user)
        return user

    @staticmethod
    def list_users(
        db: Session,
        *,
        role: UserRole | None = None,
        is_active: bool | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[User], int]:
        """Return bounded, filtered users ordered newest-first."""
        filters = []
        if role is not None:
            filters.append(User.role == role.value)
        if is_active is not None:
            filters.append(User.is_active.is_(is_active))

        total_stmt = select(func.count()).select_from(User)
        rows_stmt = select(User)
        for cond in filters:
            total_stmt = total_stmt.where(cond)
            rows_stmt = rows_stmt.where(cond)

        total = int(db.execute(total_stmt).scalar_one())
        rows = list(
            db.execute(
                rows_stmt.order_by(User.created_at.desc(), User.id.desc())
                .limit(limit)
                .offset(offset)
            )
            .scalars()
            .all()
        )
        return rows, total

    @staticmethod
    def get_user(db: Session, *, user_id: uuid.UUID) -> User:
        """Fetch a single User by UUID or raise UserNotFoundError."""
        user = db.execute(select(User).where(User.id == user_id)).scalar_one_or_none()
        if user is None:
            raise UserNotFoundError("User not found.")
        return user

    @staticmethod
    def update_user_lifecycle(
        db: Session,
        *,
        target_user_id: uuid.UUID,
        payload: UserUpdateRequest,
        actor: User,
    ) -> tuple[User, bool]:
        """Update role/is_active with deterministic row locking, admin safety, and audit."""
        try:
            # Lock target, actor, and all currently active ADMIN rows in ascending UUID order
            # to prevent write skew, actor TOCTOU races, and lock-order deadlocks.
            locked_rows = list(
                db.execute(
                    select(User)
                    .where(
                        or_(
                            User.id == target_user_id,
                            User.id == actor.id,
                            (User.role == UserRole.ADMIN.value) & (User.is_active.is_(True)),
                        )
                    )
                    .order_by(User.id.asc())
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
                .scalars()
                .all()
            )
            locked_actor = next((row for row in locked_rows if row.id == actor.id), None)
            if (
                locked_actor is None
                or not locked_actor.is_active
                or locked_actor.role != UserRole.ADMIN.value
            ):
                raise UnauthorizedActorError(
                    "Actor account is no longer active or authorized for user management."
                )

            target = next((row for row in locked_rows if row.id == target_user_id), None)
            if target is None:
                raise UserNotFoundError("User not found.")

            next_role = payload.role.value if payload.role is not None else target.role
            next_is_active = (
                payload.is_active if payload.is_active is not None else target.is_active
            )

            # Do not mutate or write an audit entry for an unchanged state.
            if next_role == target.role and next_is_active == target.is_active:
                db.rollback()
                return target, False

            leaves_active_admin = (
                target.role == UserRole.ADMIN.value
                and target.is_active
                and (next_role != UserRole.ADMIN.value or not next_is_active)
            )
            if leaves_active_admin:
                if target.id == locked_actor.id:
                    raise AdminSafetyError(
                        "Administrators cannot deactivate or demote their own account."
                    )
                active_admin_count = sum(
                    1
                    for row in locked_rows
                    if row.role == UserRole.ADMIN.value and row.is_active
                )
                if active_admin_count <= 1:
                    raise AdminSafetyError(
                        "Cannot deactivate or demote the last active administrator."
                    )

            before_state = _user_audit_snapshot(target)
            target.role = next_role
            target.is_active = next_is_active
            after_state = _user_audit_snapshot(target)

            action = "USER_LIFECYCLE_UPDATED"
            if before_state["role"] != after_state["role"] and (
                before_state["is_active"] == after_state["is_active"]
            ):
                action = "USER_ROLE_CHANGED"
            elif before_state["is_active"] != after_state["is_active"] and (
                before_state["role"] == after_state["role"]
            ):
                action = "USER_ACTIVATED" if next_is_active else "USER_DEACTIVATED"

            db.flush()
            AuditService.record_event(
                db,
                actor=locked_actor,
                action=action,
                entity_type="user",
                entity_id=target.id,
                reason=payload.reason,
                before_state=before_state,
                after_state=after_state,
            )
            db.commit()
        except Exception:
            db.rollback()
            raise

        db.refresh(target)
        return target, True

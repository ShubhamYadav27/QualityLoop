"""Shared database error diagnostics and actor-locking helpers for Milestone 3 services."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.roles import SOURCE_CORRECTION_ROLES
from app.models.auth import User

_WRITE_ROLE_VALUES: frozenset[str] = frozenset(role.value for role in SOURCE_CORRECTION_ROLES)


class UnauthorizedWriteActorError(Exception):
    """Raised when the acting user is missing, inactive, or no longer authorized to write."""


class ConcurrentConflictError(Exception):
    """Raised when PostgreSQL reports a serialization/deadlock conflict (SQLSTATE 40P01)."""


def lock_and_verify_write_actor(db: Session, actor: User) -> User:
    """Lock actor row FOR SHARE inside the active transaction and verify role/active state."""
    locked_actor = db.execute(
        select(User)
        .where(User.id == actor.id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if (
        locked_actor is None
        or not locked_actor.is_active
        or locked_actor.role not in _WRITE_ROLE_VALUES
    ):
        raise UnauthorizedWriteActorError(
            "Actor account is no longer active or authorized for this operation."
        )
    return locked_actor


def extract_pg_error_info(exc: DBAPIError) -> tuple[str | None, str | None]:
    """Extract (sqlstate, constraint_name) safely from a SQLAlchemy DBAPIError."""
    orig = exc.orig
    if orig is None:
        return None, None
    sqlstate = getattr(orig, "sqlstate", None)
    diag = getattr(orig, "diag", None)
    constraint_name = getattr(diag, "constraint_name", None) if diag is not None else None
    return (
        str(sqlstate) if sqlstate is not None else None,
        str(constraint_name) if constraint_name is not None else None,
    )


def is_deadlock_error(exc: DBAPIError) -> bool:
    """Return True when the underlying PostgreSQL error is SQLSTATE 40P01 (deadlock)."""
    sqlstate, _ = extract_pg_error_info(exc)
    return sqlstate == "40P01"

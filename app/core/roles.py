"""Canonical RBAC role definitions shared across ORM, schemas, and DB checks."""

from enum import StrEnum


class UserRole(StrEnum):
    """Approved v1 application roles."""

    ADMIN = "ADMIN"
    ANALYST = "ANALYST"
    QC_REVIEWER = "QC_REVIEWER"
    READ_ONLY = "READ_ONLY"


ALL_USER_ROLES: tuple[str, ...] = tuple(role.value for role in UserRole)
SOURCE_CORRECTION_ROLES: frozenset[UserRole] = frozenset({UserRole.ADMIN, UserRole.ANALYST})
QC_DECISION_ROLES: frozenset[UserRole] = frozenset({UserRole.ADMIN, UserRole.QC_REVIEWER})
AUDIT_LOG_READ_ROLES: frozenset[UserRole] = frozenset(
    {UserRole.ADMIN, UserRole.ANALYST, UserRole.QC_REVIEWER}
)

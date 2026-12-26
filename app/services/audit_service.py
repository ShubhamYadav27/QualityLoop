"""Transactional application audit logging and restricted read service."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.audit import AuditLog
from app.models.auth import User

_CAMEL_BOUNDARY_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_TOKEN_SPLIT_RE = re.compile(r"[^a-z0-9]+")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]")

# Normalized credential-bearing field names blocked at any nesting depth.
# Sanitization policy: key-based blocklist + tokenized suffix/pair matching protects
# structured payloads (dicts, lists, tuples) without falsely blocking benign counters
# such as 'token_count'. Limitation: free-form prose in 'reason' is not parsed for secrets.
_FORBIDDEN_NORMALIZED_KEYS = frozenset(
    {
        "password",
        "plainpassword",
        "newpassword",
        "oldpassword",
        "currentpassword",
        "passwordhash",
        "hashedpassword",
        "passworddigest",
        "passphrase",
        "secret",
        "secretkey",
        "jwtsecret",
        "jwtsecretkey",
        "signingkey",
        "clientsecret",
        "apikey",
        "xapikey",
        "token",
        "accesstoken",
        "refreshtoken",
        "idtoken",
        "authtoken",
        "bearertoken",
        "bearer",
        "authorization",
        "authheader",
        "credential",
        "credentials",
        "privatekey",
    }
)
_ALWAYS_FORBIDDEN_TOKENS = frozenset(
    {"password", "passphrase", "credential", "credentials", "authorization", "bearer"}
)
_FORBIDDEN_TRAILING_TOKENS = frozenset(
    {"secret", "token", "apikey", "secretkey", "privatekey", "signingkey"}
)
_FORBIDDEN_TRAILING_PAIRS = frozenset(
    {
        ("api", "key"),
        ("secret", "key"),
        ("private", "key"),
        ("signing", "key"),
        ("client", "secret"),
        ("password", "hash"),
        ("password", "digest"),
    }
)


def _is_forbidden_audit_key(key: str) -> bool:
    """Return True when a normalized/tokenized key identifies a credential or secret."""
    normalized = _NON_ALNUM_RE.sub("", key.lower())
    if normalized in _FORBIDDEN_NORMALIZED_KEYS:
        return True

    camel_split = _CAMEL_BOUNDARY_RE.sub(" ", key).lower()
    tokens = [tok for tok in _TOKEN_SPLIT_RE.split(camel_split) if tok]
    if not tokens:
        return False
    if any(tok in _ALWAYS_FORBIDDEN_TOKENS for tok in tokens):
        return True
    if tokens[-1] in _FORBIDDEN_TRAILING_TOKENS:
        return True
    return len(tokens) >= 2 and (tokens[-2], tokens[-1]) in _FORBIDDEN_TRAILING_PAIRS


def _sanitize_value(value: Any) -> Any:
    """Recursively copy and validate dicts, lists, and tuples without mutating input."""
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for raw_key, item in value.items():
            key_text = raw_key if isinstance(raw_key, str) else str(raw_key)
            if _is_forbidden_audit_key(key_text):
                raise ValueError(
                    f"Sensitive field '{key_text}' must never be recorded in audit_logs."
                )
            sanitized[key_text] = _sanitize_value(item)
        return sanitized
    if isinstance(value, list):
        return [_sanitize_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_sanitize_value(item) for item in value)
    return value


def _sanitize_audit_payload(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    """Validate and copy JSONB audit snapshots recursively without mutating caller data."""
    if payload is None:
        return None
    if not isinstance(payload, dict):
        raise ValueError("Audit snapshot payload must be a dictionary or None.")
    result: dict[str, Any] = _sanitize_value(payload)
    return result


class AuditService:
    """Writes immutable audit records inside the caller's database transaction."""

    @staticmethod
    def record_event(
        db: Session,
        *,
        actor: User | None,
        action: str,
        entity_type: str,
        entity_id: uuid.UUID,
        reason: str | None = None,
        before_state: dict[str, Any] | None = None,
        after_state: dict[str, Any] | None = None,
        system_actor_role: str | None = None,
    ) -> AuditLog:
        """Append an AuditLog row in the caller's active transaction without committing."""
        if actor is not None:
            actor_user_id: uuid.UUID | None = actor.id
            actor_role = actor.role
        else:
            if not system_actor_role or not system_actor_role.strip():
                raise ValueError("system_actor_role is required when actor is None.")
            actor_user_id = None
            actor_role = system_actor_role.strip()

        entry = AuditLog(
            actor_user_id=actor_user_id,
            actor_role=actor_role,
            action=action.strip(),
            entity_type=entity_type.strip(),
            entity_id=entity_id,
            reason=reason.strip() if reason is not None else None,
            before_state=_sanitize_audit_payload(before_state),
            after_state=_sanitize_audit_payload(after_state),
        )
        db.add(entry)
        db.flush()
        return entry

    @staticmethod
    def list_audit_logs(
        db: Session,
        *,
        entity_type: str | None = None,
        entity_id: uuid.UUID | None = None,
        actor_user_id: uuid.UUID | None = None,
        action: str | None = None,
        from_ts: datetime | None = None,
        to_ts: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[AuditLog], int]:
        """Return bounded, filtered audit trail rows ordered newest-first."""
        filters = []
        if entity_type is not None:
            filters.append(AuditLog.entity_type == entity_type.strip())
        if entity_id is not None:
            filters.append(AuditLog.entity_id == entity_id)
        if actor_user_id is not None:
            filters.append(AuditLog.actor_user_id == actor_user_id)
        if action is not None:
            filters.append(AuditLog.action == action.strip())
        if from_ts is not None:
            filters.append(AuditLog.created_at >= from_ts)
        if to_ts is not None:
            filters.append(AuditLog.created_at <= to_ts)

        total_stmt = select(func.count()).select_from(AuditLog)
        rows_stmt = select(AuditLog)
        for cond in filters:
            total_stmt = total_stmt.where(cond)
            rows_stmt = rows_stmt.where(cond)

        total = int(db.execute(total_stmt).scalar_one())
        rows = list(
            db.execute(
                rows_stmt.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
                .limit(limit)
                .offset(offset)
            )
            .scalars()
            .all()
        )
        return rows, total

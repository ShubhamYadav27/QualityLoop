"""Argon2id password hashing, password policy, identifier normalization, and HS256 JWT helpers."""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from jwt import PyJWTError

from app.core.config import Settings

PASSWORD_MIN_LENGTH = 12
PASSWORD_MAX_LENGTH = 128

_PASSWORD_HASHER = PasswordHasher(type=Type.ID)
_DUMMY_PASSWORD_HASH: str = _PASSWORD_HASHER.hash(
    "Vutto-QualityLoop-Dummy-Argon2id-Timing-Mitigation!2026"
)


class InvalidTokenError(Exception):
    """Raised when a bearer JWT fails signature, claim, or format validation."""


@dataclass(frozen=True, slots=True)
class AccessTokenClaims:
    """Validated claims extracted from an access JWT."""

    sub: uuid.UUID
    exp: datetime
    iat: datetime
    nbf: datetime
    iss: str
    aud: str
    token_type: Literal["access"]


def normalize_identifier(value: str) -> str:
    """Normalize usernames and emails consistently before storage or lookup."""
    return value.strip().lower()


def validate_password_policy(password: str) -> str:
    """Enforce documented password strength rules (12-128 chars, 4 classes, no NUL)."""
    if "\x00" in password:
        raise ValueError("Password must not contain null bytes.")
    if len(password) < PASSWORD_MIN_LENGTH or len(password) > PASSWORD_MAX_LENGTH:
        raise ValueError(
            f"Password must be between {PASSWORD_MIN_LENGTH} and {PASSWORD_MAX_LENGTH} characters."
        )
    has_upper = any(ch.isupper() for ch in password)
    has_lower = any(ch.islower() for ch in password)
    has_digit = any(ch.isdigit() for ch in password)
    has_symbol = any(not ch.isalnum() and not ch.isspace() for ch in password)
    if not (has_upper and has_lower and has_digit and has_symbol):
        raise ValueError(
            "Password must include uppercase, lowercase, digit, and special symbol characters."
        )
    return password


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password with Argon2id."""
    return _PASSWORD_HASHER.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Perform constant-time Argon2id password verification."""
    try:
        return bool(_PASSWORD_HASHER.verify(password_hash, plain_password))
    except (VerifyMismatchError, InvalidHashError, VerificationError):
        return False


def verify_dummy_password(plain_password: str) -> None:
    """Execute a dummy Argon2id verification to reduce user-enumeration timing leaks."""
    verify_password(plain_password, _DUMMY_PASSWORD_HASH)


def create_access_token(
    subject: uuid.UUID,
    settings: Settings,
    *,
    now: datetime | None = None,
) -> tuple[str, int]:
    """Issue a signed HS256 access JWT and return (token, expires_in_seconds)."""
    issued_at = (now or datetime.now(UTC)).astimezone(UTC)
    expires_in_seconds = settings.jwt_access_token_expire_minutes * 60
    expires_at = issued_at + timedelta(seconds=expires_in_seconds)

    payload: dict[str, object] = {
        "sub": str(subject),
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": int(issued_at.timestamp()),
        "nbf": int(issued_at.timestamp()),
        "exp": int(expires_at.timestamp()),
        "token_type": "access",
    }
    token = jwt.encode(
        payload,
        settings.jwt_secret_key.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )
    return token, expires_in_seconds


def decode_access_token(token: str, settings: Settings) -> AccessTokenClaims:
    """Cryptographically verify an HS256 access JWT and strictly validate all required claims."""
    if not token or not token.strip():
        raise InvalidTokenError("Missing bearer token.")

    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            options={
                "require": ["sub", "exp", "iat", "nbf", "iss", "aud", "token_type"],
                "verify_signature": True,
                "verify_exp": True,
                "verify_nbf": True,
                "verify_iss": True,
                "verify_aud": True,
            },
        )
    except PyJWTError as exc:
        raise InvalidTokenError("Invalid or expired access token.") from exc

    token_type = payload.get("token_type")
    if token_type != "access":
        raise InvalidTokenError("Unexpected token type.")

    sub_raw = payload.get("sub")
    if not isinstance(sub_raw, str) or not sub_raw.strip():
        raise InvalidTokenError("Missing or invalid token subject.")
    try:
        subject_uuid = uuid.UUID(sub_raw)
    except ValueError as exc:
        raise InvalidTokenError("Token subject must be a valid UUID.") from exc

    iat_raw = payload.get("iat")
    nbf_raw = payload.get("nbf")
    exp_raw = payload.get("exp")
    if not all(
        isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))
        for v in (iat_raw, nbf_raw, exp_raw)
    ):
        raise InvalidTokenError("Token timestamp claims must be numeric.")

    assert isinstance(iat_raw, (int, float)) and isinstance(nbf_raw, (int, float))
    assert isinstance(exp_raw, (int, float))
    return AccessTokenClaims(
        sub=subject_uuid,
        exp=datetime.fromtimestamp(float(exp_raw), tz=UTC),
        iat=datetime.fromtimestamp(float(iat_raw), tz=UTC),
        nbf=datetime.fromtimestamp(float(nbf_raw), tz=UTC),
        iss=str(payload["iss"]),
        aud=str(payload["aud"]),
        token_type="access",
    )

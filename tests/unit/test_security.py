"""Unit tests for Argon2id hashing, password policy, JWT claims, and schema anti-spoofing."""

from __future__ import annotations

import copy
import json
import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.roles import UserRole
from app.core.security import (
    InvalidTokenError,
    create_access_token,
    decode_access_token,
    hash_password,
    normalize_identifier,
    validate_password_policy,
    verify_dummy_password,
    verify_password,
)
from app.schemas.auth import LoginRequest
from app.schemas.users import UserCreateRequest, UserUpdateRequest
from app.services.audit_service import _sanitize_audit_payload


def _test_settings(**overrides: object) -> Settings:
    params: dict[str, object] = {
        "_env_file": None,
        "app_env": "test",
        "database_url": "postgresql+psycopg://vutto_app:testpass@localhost:5432/vutto_qualityloop_test",
        "jwt_secret_key": "unit-test-secret-key-at-least-32-bytes-long",
        "jwt_algorithm": "HS256",
        "jwt_access_token_expire_minutes": 30,
        "jwt_issuer": "vutto-qualityloop",
        "jwt_audience": "vutto-qualityloop-api",
    }
    params.update(overrides)
    return Settings(**params)  # type: ignore[arg-type]


def test_argon2id_hashing_and_verification() -> None:
    plain = "StrongPass!2026"
    hashed = hash_password(plain)
    assert hashed.startswith("$argon2id$")
    assert plain not in hashed
    assert verify_password(plain, hashed) is True
    assert verify_password("WrongPass!2026", hashed) is False
    assert verify_password(plain, "not-a-valid-argon2-hash") is False


def test_dummy_password_verification_completes_safely() -> None:
    verify_dummy_password("AnyAttemptedPass!2026")


def test_password_policy_and_identifier_normalization() -> None:
    assert normalize_identifier("  Alice.Admin@Example.COM ") == "alice.admin@example.com"
    assert validate_password_policy("ValidPass!2026") == "ValidPass!2026"

    for bad in (
        "Short!1",
        "alllowercase12!",
        "ALLUPPERCASE12!",
        "NoDigitsHere!!",
        "NoSymbolHere123",
    ):
        with pytest.raises(ValueError):
            validate_password_policy(bad)


def test_jwt_create_and_decode_roundtrip() -> None:
    settings = _test_settings()
    uid = uuid.uuid4()
    token, expires_in = create_access_token(uid, settings)
    assert expires_in == 1800

    claims = decode_access_token(token, settings)
    assert claims.sub == uid
    assert claims.iss == settings.jwt_issuer
    assert claims.aud == settings.jwt_audience
    assert claims.token_type == "access"


def test_jwt_rejects_tampered_signature() -> None:
    settings = _test_settings()
    token, _ = create_access_token(uuid.uuid4(), settings)
    header, payload, sig = token.split(".")
    tampered_sig = ("A" if sig[0] != "A" else "B") + sig[1:]
    with pytest.raises(InvalidTokenError):
        decode_access_token(f"{header}.{payload}.{tampered_sig}", settings)


def test_jwt_rejects_expired_token() -> None:
    settings = _test_settings(jwt_access_token_expire_minutes=5)
    old_now = datetime.now(UTC) - timedelta(minutes=10)
    token, _ = create_access_token(uuid.uuid4(), settings, now=old_now)
    with pytest.raises(InvalidTokenError):
        decode_access_token(token, settings)


def test_jwt_rejects_wrong_issuer_or_audience() -> None:
    settings = _test_settings()
    token, _ = create_access_token(uuid.uuid4(), settings)

    with pytest.raises(InvalidTokenError):
        decode_access_token(token, _test_settings(jwt_issuer="other-issuer"))

    with pytest.raises(InvalidTokenError):
        decode_access_token(token, _test_settings(jwt_audience="other-audience"))


def test_jwt_rejects_invalid_subject_missing_claims_and_wrong_type() -> None:
    settings = _test_settings()
    now = datetime.now(UTC)
    secret = settings.jwt_secret_key.get_secret_value()

    bad_sub = jwt.encode(
        {
            "sub": "not-a-uuid",
            "iss": settings.jwt_issuer,
            "aud": settings.jwt_audience,
            "iat": int(now.timestamp()),
            "nbf": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=15)).timestamp()),
            "token_type": "access",
        },
        secret,
        algorithm="HS256",
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(bad_sub, settings)

    missing_nbf = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "iss": settings.jwt_issuer,
            "aud": settings.jwt_audience,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=15)).timestamp()),
            "token_type": "access",
        },
        secret,
        algorithm="HS256",
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(missing_nbf, settings)

    wrong_type = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "iss": settings.jwt_issuer,
            "aud": settings.jwt_audience,
            "iat": int(now.timestamp()),
            "nbf": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=15)).timestamp()),
            "token_type": "refresh",
        },
        secret,
        algorithm="HS256",
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(wrong_type, settings)


def test_write_schemas_forbid_extra_actor_fields() -> None:
    with pytest.raises(ValidationError):
        LoginRequest.model_validate(
            {
                "identifier": "alice",
                "password": "StrongPassword!1",
                "actor_id": str(uuid.uuid4()),
            }
        )

    for spoof_key in ("actor_user_id", "actor_id", "created_by", "actor_role"):
        with pytest.raises(ValidationError):
            UserCreateRequest.model_validate(
                {
                    "username": "alice_1",
                    "email": "alice@example.test",
                    "password": "StrongPassword!1",
                    "role": UserRole.ANALYST.value,
                    spoof_key: str(uuid.uuid4()),
                }
            )
        with pytest.raises(ValidationError):
            UserUpdateRequest.model_validate(
                {
                    "is_active": False,
                    "reason": "Offboarding",
                    spoof_key: str(uuid.uuid4()),
                }
            )

    with pytest.raises(ValidationError):
        UserUpdateRequest.model_validate({"reason": "Missing mutation field"})


def test_jwt_rejects_boolean_timestamp_claims() -> None:
    settings = _test_settings()
    now = datetime.now(UTC)
    secret = settings.jwt_secret_key.get_secret_value()

    exp_ts = int((now + timedelta(minutes=10)).timestamp())
    iat_ts = int(now.timestamp())
    for bad_claims in (
        {"iat": True, "nbf": iat_ts, "exp": exp_ts},
        {"iat": iat_ts, "nbf": False, "exp": exp_ts},
        {"iat": iat_ts, "nbf": iat_ts, "exp": True},
    ):
        tok = jwt.encode(
            {
                "sub": str(uuid.uuid4()),
                "iss": settings.jwt_issuer,
                "aud": settings.jwt_audience,
                "token_type": "access",
                **bad_claims,
            },
            secret,
            algorithm="HS256",
        )
        with pytest.raises(InvalidTokenError):
            decode_access_token(tok, settings)


def test_audit_payload_sanitizer_blocks_secrets() -> None:
    forbidden_keys = (
        "password",
        "plain_password",
        "password_hash",
        "password_digest",
        "secret",
        "secret_key",
        "jwt_secret_key",
        "api_key",
        "client_secret",
        "token",
        "access_token",
        "refresh_token",
        "authorization",
        "bearer",
        "credential",
        "private_key",
        "accessToken",
        "refreshToken",
        "password-hash",
        "SECRET_KEY",
        "X-Api-Key",
        "Bearer_Auth",
        "user.password",
        " pass-word ",
        "clientSecret",
        "oauth_bearer",
    )
    for bad_key in forbidden_keys:
        with pytest.raises(ValueError):
            _sanitize_audit_payload({bad_key: "leaked-val"})

    # Nested dict, list containing dicts, and mixed deeply nested tuple/list/dict
    for nested_payload in (
        {"outer": {"inner": {"secret_key": "leaked-val"}}},
        {"items": [{"password": "leaked-val"}]},
        {"groups": [({"nested": [{"accessToken": "leaked-val"}]},)]},
        {"headers": [{"Authorization": "Bearer leaked-val"}]},
    ):
        with pytest.raises(ValueError):
            _sanitize_audit_payload(nested_payload)

    # Legitimate business fields, unexpected scalars, and input immutability
    original: dict[str, object] = {
        "role": "ANALYST",
        "is_active": True,
        "token_count": 3,
        "max_tokens": 500,
        "vehicle_code": "VEH-123",
        "tags": ["brake", {"ok": 1, "ratio": 0.5, "empty": None}],
        "tuple_meta": (1, {"note": "safe"}),
    }
    snapshot = copy.deepcopy(original)
    clean = _sanitize_audit_payload(original)
    assert clean == original
    assert clean is not original
    assert clean["tags"] is not original["tags"]
    assert original == snapshot
    assert "leaked-val" not in repr(clean)

    # Sanitized dict/list/tuple structure serializes cleanly to JSON (tuple -> array)
    serialized = json.dumps(clean)
    deserialized = json.loads(serialized)
    assert deserialized["tuple_meta"] == [1, {"note": "safe"}]
    assert deserialized["token_count"] == 3

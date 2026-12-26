"""Unit tests for configuration validation, role parity, metadata, and liveness/unready health."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import CheckConstraint
from sqlalchemy.exc import OperationalError

from app.core.config import Settings
from app.core.roles import (
    ALL_USER_ROLES,
    AUDIT_LOG_READ_ROLES,
    QC_DECISION_ROLES,
    SOURCE_CORRECTION_ROLES,
    UserRole,
)
from app.db.base import Base
from app.db.models_registry import import_all_models
from app.db.session import get_db
from app.main import create_app


def test_metadata_registers_exactly_21_tables() -> None:
    import_all_models()
    expected = {
        "users",
        "audit_logs",
        "vehicles",
        "vehicle_registration_history",
        "vendors",
        "parts",
        "refurb_records",
        "refurb_parts",
        "warranty_claims",
        "service_events",
        "claim_evidence",
        "claim_attribution_assessments",
        "claim_part_links",
        "failure_patterns",
        "pattern_detection_runs",
        "failure_pattern_snapshots",
        "pattern_evidence",
        "cost_entries",
        "qc_prevention_rules",
        "qc_rule_versions",
        "qc_rule_approvals",
    }
    assert set(Base.metadata.tables.keys()) == expected
    assert len(Base.metadata.tables) == 21


def test_settings_rejects_short_or_placeholder_production_secrets() -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            app_env="production",
            database_url="postgresql+psycopg://vutto_app:realpass@localhost:5432/db",
            jwt_secret_key="short",
        )

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            app_env="production",
            database_url="postgresql+psycopg://vutto_app:realpass@localhost:5432/db",
            jwt_secret_key="replace_with_32_plus_char_random_secret_in_env",
        )


def test_settings_rejects_sqlite_or_psycopg2_urls() -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            app_env="local",
            database_url="sqlite:///./local.db",
            jwt_secret_key="x" * 32,
        )

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            app_env="local",
            database_url="postgresql+psycopg2://u:p@localhost:5432/db",
            jwt_secret_key="x" * 32,
        )


def test_gitignore_excludes_dotenv() -> None:
    gitignore = Path(__file__).resolve().parents[2] / ".gitignore"
    lines = {line.strip() for line in gitignore.read_text(encoding="utf-8").splitlines()}
    assert ".env" in lines


def test_role_parity_across_core_and_orm() -> None:
    assert set(ALL_USER_ROLES) == {"ADMIN", "ANALYST", "QC_REVIEWER", "READ_ONLY"}
    assert {UserRole.ADMIN, UserRole.ANALYST} == SOURCE_CORRECTION_ROLES
    assert {UserRole.ADMIN, UserRole.QC_REVIEWER} == QC_DECISION_ROLES
    assert UserRole.READ_ONLY not in AUDIT_LOG_READ_ROLES

    import_all_models()
    users_table = Base.metadata.tables["users"]
    role_checks = [c for c in users_table.constraints if c.name == "ck_users_role_valid"]
    assert len(role_checks) == 1
    assert isinstance(role_checks[0], CheckConstraint)
    sql_text = str(role_checks[0].sqltext)
    for role in ALL_USER_ROLES:
        assert f"'{role}'" in sql_text


def test_health_live_has_no_db_dependency_and_ready_handles_db_error() -> None:
    app = create_app()

    def _broken_db() -> object:
        class _BrokenSession:
            def execute(self, *_args: object, **_kwargs: object) -> None:
                raise OperationalError("SELECT 1", {}, Exception("connection refused"))

        yield _BrokenSession()

    app.dependency_overrides[get_db] = _broken_db
    client = TestClient(app)

    live_resp = client.get("/api/v1/health/live")
    assert live_resp.status_code == 200
    assert live_resp.json() == {"status": "alive"}

    ready_resp = client.get("/api/v1/health/ready")
    assert ready_resp.status_code == 503
    assert ready_resp.json() == {"status": "not_ready", "database": "unavailable"}

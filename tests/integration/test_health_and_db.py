"""PostgreSQL 16 connectivity, Alembic revision, schema count, and health API integration tests."""

import sqlalchemy
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import sessionmaker

from app.db.session import get_db
from app.main import create_app


def test_postgres_16_and_sqlalchemy_2x_verified(app_engine: Engine) -> None:
    assert sqlalchemy.__version__.startswith("2.")
    with app_engine.connect() as conn:
        row = conn.execute(text("SELECT version(), current_user")).fetchone()
        assert row is not None
        assert "PostgreSQL 16." in row[0]
        assert row[1] == "vutto_app"


def test_alembic_revision_and_exact_21_tables(migrator_engine: Engine) -> None:
    with migrator_engine.connect() as conn:
        rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert rev == "0003_milestone1_insert_guards"

        tables = {
            row[0]
            for row in conn.execute(
                text(
                    "SELECT tablename FROM pg_tables "
                    "WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
                )
            ).fetchall()
        }
        assert len(tables) == 21
        assert "qc_prevention_rules" in tables
        assert "claim_attribution_assessments" in tables

        qc_schema_owner = conn.execute(
            text(
                "SELECT pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname = 'qc_internal'"
            )
        ).scalar_one()
        assert qc_schema_owner == "vutto_migrator"


def test_health_endpoints_against_real_postgres(app_engine: Engine) -> None:
    app = create_app()
    test_factory = sessionmaker(bind=app_engine, autoflush=False, autocommit=False)

    def _override_db() -> object:
        db = test_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    client = TestClient(app)

    live_resp = client.get("/api/v1/health/live")
    assert live_resp.status_code == 200
    assert live_resp.json() == {"status": "alive"}

    ready_resp = client.get("/api/v1/health/ready")
    assert ready_resp.status_code == 200
    assert ready_resp.json() == {"status": "ready", "database": "connected"}


def test_health_ready_returns_503_when_postgres_unreachable() -> None:
    app = create_app()
    dead_engine = create_engine(
        "postgresql+psycopg://vutto_app:invalid@127.0.0.1:59999/vutto_qualityloop_test",
        connect_args={"connect_timeout": 1},
    )
    dead_factory = sessionmaker(bind=dead_engine, autoflush=False, autocommit=False)

    def _dead_db() -> object:
        db = dead_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _dead_db
    client = TestClient(app)
    try:
        resp = client.get("/api/v1/health/ready")
        assert resp.status_code == 503
        assert resp.json() == {"status": "not_ready", "database": "unavailable"}
    finally:
        dead_engine.dispose()

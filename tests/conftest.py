"""Pytest fixtures for isolated PostgreSQL 16 integration tests."""

from collections.abc import Generator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _alembic_config(migration_url: str) -> Config:
    cfg = Config(str(PROJECT_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", migration_url)
    return cfg


@pytest.fixture(scope="session")
def test_urls() -> tuple[str, str]:
    """Return (runtime_app_url, migrator_url) strictly for isolated test database."""
    settings = get_settings()
    if settings.test_database_url is None or settings.test_migration_database_url is None:
        pytest.fail("TEST_DATABASE_URL and TEST_MIGRATION_DATABASE_URL must be configured.")
    app_url = settings.test_database_url.get_secret_value()
    mig_url = settings.test_migration_database_url.get_secret_value()
    if "_test" not in app_url or "_test" not in mig_url:
        pytest.fail("Automated integration tests must target a dedicated *_test database.")
    return app_url, mig_url


@pytest.fixture(scope="session")
def migrated_test_db(test_urls: tuple[str, str]) -> Generator[tuple[str, str], None, None]:
    """Reset and apply 0001_initial_schema cleanly against isolated PostgreSQL 16 test DB."""
    app_url, mig_url = test_urls
    cfg = _alembic_config(mig_url)
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield app_url, mig_url


@pytest.fixture(scope="session")
def app_engine(migrated_test_db: tuple[str, str]) -> Generator[Engine, None, None]:
    """Runtime engine connecting as unprivileged vutto_app role."""
    app_url, _ = migrated_test_db
    engine = create_engine(app_url, pool_pre_ping=True)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture(scope="session")
def migrator_engine(migrated_test_db: tuple[str, str]) -> Generator[Engine, None, None]:
    """Migration engine connecting as vutto_migrator role for catalog inspection."""
    _, mig_url = migrated_test_db
    engine = create_engine(mig_url, pool_pre_ping=True)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture()
def app_session(app_engine: Engine) -> Generator[Session, None, None]:
    """Synchronous SQLAlchemy session running as unprivileged vutto_app."""
    factory = sessionmaker(
        bind=app_engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    session = factory()
    try:
        yield session
    finally:
        session.close()

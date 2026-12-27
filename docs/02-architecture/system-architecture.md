# System Architecture

Vutto QualityLoop is implemented as a **Modular Monolith** backed by one authoritative **PostgreSQL 16** database (`IMPLEMENTED`).

## Locked Technology Stack

| Layer | Technology | Repository Source |
| --- | --- | --- |
| **Runtime** | Python `>=3.12,<3.13` | [pyproject.toml](../../pyproject.toml) |
| **Web Framework** | FastAPI + Uvicorn | [app/main.py](../../app/main.py) |
| **Validation & Config** | Pydantic v2 + `pydantic-settings` | [app/core/config.py](../../app/core/config.py), [app/schemas/](../../app/schemas/) |
| **ORM & Driver** | SQLAlchemy 2.x (synchronous) + `psycopg[binary]` v3 | [app/db/session.py](../../app/db/session.py) |
| **Database & Migrations** | PostgreSQL `16-alpine` + Alembic (`transaction_per_migration=True`) | [docker-compose.yml](../../docker-compose.yml), [migrations/env.py](../../migrations/env.py) |
| **Security** | `argon2-cffi` (Argon2id) + `PyJWT` (HS256) | [app/core/security.py](../../app/core/security.py) |
| **Verification** | `pytest`, `ruff`, `mypy` (`strict = true`) | [pyproject.toml](../../pyproject.toml), [tests/](../../tests/) |

## High-Level System Architecture

```mermaid
flowchart TB
    subgraph Clients["Callers (Local / Integration Clients)"]
        HTTP["HTTP / REST Client (Bearer JWT)"]
        CLI["Local Dev CLI (python -m app.cli bootstrap-admin)"]
    end

    subgraph App["FastAPI Modular Monolith (Vutto QualityLoop)"]
        Main["app/main.py (create_app, /api/v1)"]
        Deps["app/api/dependencies.py (get_current_user, require_roles)"]
        Routers["app/api/v1/{health,auth,users,audit,vehicles,vendors,parts}.py"]
        Services["app/services/{auth,user,audit,vehicle,vendor,part}_service.py"]
        Core["app/core/{config,security,roles,normalization}.py"]
        Models["app/models/* (21 SQLAlchemy ORM Models)"]
    end

    subgraph Data["PostgreSQL 16 Container (vutto-qualityloop-postgres)"]
        DevDB["vutto_qualityloop (public 21 tables + qc_internal)"]
        TestDB["vutto_qualityloop_test (isolated test DB)"]
    end

    HTTP --> Main --> Deps --> Routers --> Services
    CLI --> Services
    Services --> Core
    Services --> Models
    Models -->|"psycopg v3 as vutto_app (pool_pre_ping)"| DevDB
    Alembic["Alembic CLI (0001..0005)"] -->|"as vutto_migrator"| DevDB
    Pytest["pytest (tests/integration)"] -->|"vutto_app & vutto_migrator"| TestDB
```

## Architectural Principles (`IMPLEMENTED` / `DATABASE-ENFORCED`)

1. **PostgreSQL Is Authoritative**: Critical invariants—append-only audit/evidence protection, version-chain links, unique active plates/serials, historical `source_event_id` uniqueness, and `OPEN → UNDER_REVIEW → CLOSED` claim lifecycle rules—live inside PostgreSQL (`constraints`, `triggers`, `indexes`, `SECURITY DEFINER` routines), not only Python.
2. **Least-Privilege Connection Split**: FastAPI and CLI connect exclusively as `vutto_app`, while Alembic migrations and DDL are owned by `vutto_migrator`.
3. **Explicit Synchronous Transactions**: `get_db()` yields a synchronous SQLAlchemy `Session` (`autoflush=False, autocommit=False, expire_on_commit=False`). Business services own `commit()` / `rollback()`.

# Vutto QualityLoop — Warranty-to-Refurbishment Failure Intelligence Engine

An evidence-backed PostgreSQL 16 and FastAPI modular monolith tracing post-sale warranty claims back to vehicle refurbishment records and installed components without overclaiming causation.

> **Portfolio Prototype Disclaimer**: Vutto QualityLoop is an independent engineering prototype using synthetic data only. It does not imply access to Vutto's internal systems, processes, employees, or confidential data, does not claim production deployment or realized operational savings, and never equates statistical correlation or deterministic evidence matches with proven root-cause causation.

---

## 1. Product Overview

Vutto QualityLoop connects vehicle identity, supplier/part catalogs, refurbishment installations, warranty claims, and inspection evidence through an auditable, database-hardened workflow:

```text
Vehicle → Refurbishment → Installed Parts → Warranty Claim → Service Events & Evidence
       → Evidence-Based Attribution → Repeat-Failure Intelligence → Financial Exposure → Preventive QC (Human Approval)
```

## 2. Problem Being Addressed (Hypothesis & Traceability Context)

In refurbished-vehicle operations, post-sale warranty incidents and refurbishment workshop records often live in disconnected operational records. When a component fails after refurbishment, engineering and quality teams need an auditable answer to:

1. Which specific parts (SKU, vendor, serial, batch, install/removal timestamps) were installed on a vehicle? (`PLANNED` APIs; `IMPLEMENTED` DB schema)
2. Which warranty claims and diagnostic service events occurred after refurbishment? (`PLANNED` APIs; `DATABASE-ENFORCED` M4 Migration 0005 foundation)
3. Which installed parts are temporally eligible candidates matching recorded evidence—without inventing unsupported causal claims? (`PLANNED` M5)
4. What financial exposure is actually known versus missing or pending assessment? (`PLANNED` M6)
5. Which preventive QC checks have been reviewed and approved by a human? (`PLANNED` M8)

See [Product Overview](docs/01-product/product-overview.md) and [Problem Statement](docs/01-product/problem-statement.md).

## 3. Product Vision

Provide a deterministic, replay-verifiable, audit-complete backend foundation where historical refurbishment facts, warranty evidence, financial records (`NUMERIC(12, 2)` in `INR`), attribution assessments, and human QC approvals remain immutable once recorded and auditable end-to-end.

## 4. Current Implementation Status

As of Git commit `6effe402319ae1ce66ef9393d9274dbe51173258` (`main`):

- **Implemented & Verified**: Database foundation (**21 application tables** across `public` + `qc_internal`), Alembic migrations `0001`–`0005`, Argon2id/HS256 JWT authentication, DB-backed 4-role RBAC, user lifecycle management, transactional `AuditService`, Vehicle + Registration History master APIs, Vendor master APIs, Part catalog APIs, and M4 traceability DB hardening (Migration `0005`).
- **Next Planned Work (NOT IMPLEMENTED)**: **M4 Phase A — Refurbishment Application Layer** (`refurb_records` & `refurb_parts` endpoints), followed by **M4 Phase B** (Warranty Claims, Service Events, Claim Evidence & Traceability APIs).

## 5. Milestone Completion Table

| Milestone | Scope | Commit | Status |
| --- | --- | --- | --- |
| **M1** | 21-table PostgreSQL schema, role split, versioned source & QC DB invariants (`0001`–`0003`) | `5a371d4` | `IMPLEMENTED` / `TESTED` |
| **M2** | Argon2id + HS256 JWT auth, DB-backed RBAC, user lifecycle, `bootstrap-admin` CLI, audit sanitizer | `f2661bf` | `IMPLEMENTED` / `TESTED` |
| **M3 (DB + App)** | Migration `0004` (`refurb_parts` removal & reg history immutability); Vehicle, Registration, Vendor & Part APIs | `8a606a6`, `d7f655f` | `IMPLEMENTED` / `TESTED` |
| **M4 Migration `0005`** | Append-only `service_events` & `claim_evidence`, claim lifecycle (`OPEN → UNDER_REVIEW → CLOSED`), refurb consistency | `6effe40` | `ACCEPTED — M4 MIGRATION 0005` |
| **M4 Phase A** | Refurbishment Records & Installed/Removed Parts application APIs | — | `PLANNED` (`NOT IMPLEMENTED`) |
| **M4 Phase B** | Warranty Claims, Service Events, Evidence & Lineage Traceability APIs | — | `PLANNED` (`NOT IMPLEMENTED`) |
| **M5–M8** | Attribution engine, INR financial exposure (`cost_entries` hardening), repeat failure intelligence, QC approval workflow | — | `PLANNED` (`NOT IMPLEMENTED`) |

See [Milestone Status](docs/08-milestones/milestone-status.md).

## 6. Key Implemented Capabilities

- `IMPLEMENTED` **Health Probes**: `/api/v1/health/live` (no DB) and `/api/v1/health/ready` (`SELECT 1` DB check, `503` when unreachable).
- `IMPLEMENTED` **Authentication & DB-Backed RBAC**: Argon2id hashing (`argon2-cffi`), strict HS256 JWT validation (`sub`, `exp`, `iat`, `nbf`, `iss`, `aud`, `token_type="access"`), live `public.users` active/role revalidation per request, and 4 roles (`ADMIN`, `ANALYST`, `QC_REVIEWER`, `READ_ONLY`).
- `IMPLEMENTED` **ADMIN User Management**: Provisioning, filtered listing, single-user retrieval, lifecycle updates with ascending-UUID locking preventing self-lockout and last-admin removal, plus local-only `bootstrap-admin` CLI.
- `IMPLEMENTED` **Transactional Audit Logging**: `AuditService.record_event` flushes JSONB snapshots atomically with caller commits, recursively rejects credential-bearing keys, and exposes `GET /api/v1/audit-logs` to `ADMIN`, `ANALYST`, and `QC_REVIEWER`.
- `IMPLEMENTED` **Vehicle, Registration, Vendor & Part APIs**: Server-side identifier normalization (`vehicle_code`, `vin_or_chassis_no`, `registration_no`, `vendor_code`, `part_sku`, `part_category`), atomic registration replacement with PostgreSQL triggers protecting closed history, and actor row locking (`FOR SHARE`).
- `DATABASE-ENFORCED` **Traceability & Lifecycle Guards (`0001`–`0005`)**: Versioned source chains (`refurb_records`, `refurb_parts`, `warranty_claims`), `SECURITY DEFINER` correction procedures, `qc_internal` QC lifecycle procedures, append-only `service_events` & `claim_evidence`, claim status state machine, and attribution-replay temporal cutoffs.

## 7. Technology Stack

- **Language & Runtime**: Python `>=3.12,<3.13`
- **Web & Validation**: FastAPI, Pydantic v2, `pydantic-settings`, Uvicorn
- **Persistence & Migrations**: PostgreSQL 16 (`postgres:16-alpine`), SQLAlchemy 2.x (synchronous), `psycopg[binary]` (psycopg v3), Alembic (`transaction_per_migration=True`)
- **Security**: `argon2-cffi` (Argon2id), `PyJWT` (HS256)
- **Tooling & Quality**: Docker Compose, `uv` (venv/pip install via `pyproject.toml`), `pytest`, `ruff`, `mypy` (`strict = true`)

## 8. Architecture Summary

Vutto QualityLoop is a **Modular Monolith** with FastAPI routers delegating to synchronous SQLAlchemy service classes inside explicit transaction boundaries (`autoflush=False`, `autocommit=False`, `expire_on_commit=False`). PostgreSQL 16 is the authoritative invariant store: business services enforce normalized input validation, actor `FOR SHARE` revalidation, and transactional `AuditService` records, while PostgreSQL triggers, CHECK constraints, partial unique indexes, and `SECURITY DEFINER` functions enforce immutability, version chains, and role separation even against unprivileged SQL writes.

## 9. High-Level Architecture Diagram

```mermaid
flowchart LR
    Client["HTTP Client / Reviewer"] -->|Bearer JWT| API["FastAPI App (app/main.py)"]
    CLI["Local Bootstrap CLI (app/cli.py)"] --> Services
    API --> Deps["Auth & RBAC Dependencies (get_current_user / require_roles)"]
    Deps --> Services["Domain Services (Auth, User, Vehicle, Vendor, Part, Audit)"]
    Services -->|"vutto_app (unprivileged)"| PG["PostgreSQL 16 (public + qc_internal)"]
    Alembic["Alembic Migrations (0001..0005)"] -->|"vutto_migrator (owner)"| PG
```

See [System Architecture](docs/02-architecture/system-architecture.md) and [Application Architecture](docs/02-architecture/application-architecture.md).

## 10. Database Summary

- **Schema Count**: Exactly **21 application tables** in `public` (plus `alembic_version`) and a private `qc_internal` schema owned by `vutto_migrator`.
- **Current Alembic Head**: `0005_m4_traceability_hardening` (linear chain from `0001_initial_schema`).
- **Role Split**: `vutto_migrator` owns all tables, triggers, and functions; `vutto_app` holds minimal `SELECT`/`INSERT` (plus `UPDATE` only on designated mutable tables: `users`, `vehicles`, `vehicle_registration_history`, `vendors`, `parts`, `cost_entries`, `failure_patterns`) and zero `DELETE`/`TRUNCATE`/`DDL` privileges.

See [Schema Overview](docs/03-database/schema-overview.md) and [Table Catalog](docs/03-database/table-catalog.md).

## 11. Security and RBAC Summary

- **Roles**: `ADMIN`, `ANALYST`, `QC_REVIEWER`, `READ_ONLY`.
- **Trust Boundary Note**: PostgreSQL connects through the shared `vutto_app` application pool and cannot independently verify a JWT signature; FastAPI resolves the authenticated user from the database on every request and locks the actor row `FOR SHARE` inside write transactions, while PostgreSQL `SECURITY DEFINER` procedures (`public.correct_*`, `qc_internal.qc_*`) independently re-check `public.users` (`is_active` and role).

See [Security Overview](docs/04-security/security-controls.md), [Authorization & RBAC](docs/04-security/authorization-and-rbac.md), and [Threat Model](docs/04-security/threat-model.md).

## 12. Versioning and Auditability Summary

- **Append-Only Tables**: `audit_logs`, `service_events`, `claim_evidence`, `claim_attribution_assessments`, `claim_part_links`, `pattern_detection_runs`, `failure_pattern_snapshots`, `pattern_evidence`, `qc_rule_approvals` (protected by `BEFORE UPDATE OR DELETE` + `BEFORE TRUNCATE` triggers).
- **Versioned Source Entities**: `refurb_records`, `refurb_parts`, and `warranty_claims` retain immutable historical snapshots linked by `logical_*_id`, `record_version`, `is_current`, `superseded_by_id`, `superseded_at`, and non-blank `correction_reason`.
- **Child Foreign-Key Preservation**: Child tables reference historical `warranty_claims(id)` rows; future M4 Phase B claim reads will aggregate children across `logical_claim_id` while writes target `is_current = true` under lock.

See [Versioning & Lineage](docs/02-architecture/versioning-and-lineage.md) and [Audit Logging](docs/04-security/audit-logging.md).

## 13. API Overview

Only the **22 HTTP endpoints across 14 OpenAPI paths** (`health`, `auth`, `users`, `audit-logs`, `vehicles`, `vendors`, and `parts`) are currently implemented under `/api/v1`. Refurbishment, warranty claim, attribution, financial, repeat-pattern, and QC APIs are **NOT IMPLEMENTED**.

See [API Overview](docs/05-api/api-overview.md).

## 14. Repository Structure

```text
C:\Vutto QualityLoop
├── README.md
├── pyproject.toml
├── alembic.ini
├── docker-compose.yml
├── .env.example
├── docker/postgres/init-roles.sh
├── app/
│   ├── main.py, cli.py
│   ├── api/ (dependencies.py, v1/{health,auth,users,audit,vehicles,vendors,parts}.py)
│   ├── core/ (config.py, security.py, roles.py, normalization.py)
│   ├── db/ (base.py, session.py, models_registry.py)
│   ├── models/ (10 SQLAlchemy modules defining 21 tables)
│   ├── schemas/ (health, auth, users, audit, vehicles, vendors, parts)
│   └── services/ (auth_service, user_service, audit_service, vehicle_service, vendor_service, part_service, pg_errors)
├── migrations/versions/ (0001..0005)
├── tests/
│   ├── conftest.py
│   ├── unit/ (test_config_and_roles, test_normalization, test_security)
│   └── integration/ (test_auth_rbac_audit, test_dbre_invariants, test_health_and_db, test_m4_migration_0005, test_schema_and_invariants, test_vehicles_vendors_parts)
└── docs/ (01-product .. 08-milestones, adr)
```

## 15–21. Quickstart, Configuration, Migrations, App & Quality Commands (Windows PowerShell)

```powershell
# 15. Setup virtual environment & install editable dev package
uv venv .venv --python 3.12
.\.venv\Scripts\Activate.ps1
uv pip install -e ".[dev]"

# 16. Environment configuration (replace all placeholders before starting)
Copy-Item .env.example .env

# 17. Start PostgreSQL 16 (dev + isolated *_test DB + vutto_migrator/vutto_app roles)
docker-compose up -d --wait
docker-compose ps

# 18. Apply & verify migrations (against dev DB as vutto_migrator)
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\alembic.exe current

# 19. Bootstrap initial local admin (only in local/test when no ADMIN exists) & run API
$env:VUTTO_BOOTSTRAP_ADMIN_PASSWORD = "<strong-password-12-to-128-chars>"
.\.venv\Scripts\python.exe -m app.cli bootstrap-admin --username local_admin --email local_admin@example.test
Remove-Item Env:VUTTO_BOOTSTRAP_ADMIN_PASSWORD
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --reload

# 20. Run tests (executes strictly against isolated *_test DB)
.\.venv\Scripts\pytest.exe -v

# 21. Static analysis
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\mypy.exe app tests
```

See [Local Development](docs/07-operations/local-development.md), [Environment Configuration](docs/07-operations/environment-configuration.md), and [Migration Runbook](docs/07-operations/database-migration-runbook.md).

## 22. Documentation Index

Start at [docs/README.md](docs/README.md) for the complete navigable index across Product, Architecture, Database, Security, API, Engineering, Operations, Milestones, and ADRs.

## 23. Known Limitations

- **Unexposed Domains**: 15 of the 21 tables (`refurb_records`, `refurb_parts`, `warranty_claims`, `service_events`, `claim_evidence`, `claim_attribution_assessments`, `claim_part_links`, `cost_entries`, `failure_patterns`, `pattern_detection_runs`, `failure_pattern_snapshots`, `pattern_evidence`, `qc_prevention_rules`, `qc_rule_versions`, `qc_rule_approvals`) do not yet have FastAPI endpoints or service modules; only 6 application tables (`users`, `audit_logs`, `vehicles`, `vehicle_registration_history`, `vendors`, `parts`) are exposed via `/api/v1`.
- **`cost_entries` Hardening Deferred**: `vutto_app` still holds `UPDATE` privilege on `cost_entries` and lacks a composite `(service_event_id, warranty_claim_id)` FK (deferred to M6).
- **ORM Metadata Sync**: [app/models/warranty.py](app/models/warranty.py) does not yet declare the three Migration `0005` `CheckConstraint`s in Python metadata (deferred to M4 Phase B).
- **Audit Payload Sanitizer Scope**: `_sanitize_audit_payload` blocks secret-bearing keys in structured JSONB dicts/lists/tuples but cannot inspect unstructured free-text `reason` strings.
- **Synthetic Data & Non-Production Status**: No production deployment, customer data, or external telemetry integration exists.

## 24. Next Milestone

**M4 Phase A — Refurbishment Application Layer** (`PLANNED`): Implement `refurb_records` and `refurb_parts` create/read/list and `correct_refurb_*` / removal APIs with actor revalidation, RBAC (`ADMIN`/`ANALYST`), and `vutto_app` integration tests. See [M4 Phase A Plan](docs/08-milestones/m4-phase-a-plan.md).

## 25. Scope Boundaries and Non-Goals

- **Modular Monolith Only**: No microservices, Kubernetes, Redis, Celery, Kafka, or distributed event bus.
- **Synthetic Data Only**: No claims of Vutto production access, confidential internal metrics, or measured business ROI.
- **No Unfounded Causal Claims**: Evidence records and deterministic links never imply proven causation. See [Scope & Non-Goals](docs/01-product/scope-and-non-goals.md).

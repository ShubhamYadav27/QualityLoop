# Vutto QualityLoop — Warranty-to-Refurbishment Failure Intelligence Engine

> **Portfolio Prototype Disclaimer**: Vutto QualityLoop is an independent portfolio engineering prototype using synthetic data only. It does not imply access to Vutto's internal systems, processes, employees, or confidential data, does not claim production deployment or measured operational savings, and never treats statistical correlation or deterministic evidence links as proven causation.

---

## Architecture Overview (Milestone 1 Foundation)

- **Style**: Modular Monolith
- **Stack**: Python 3.12+, FastAPI, PostgreSQL 16, SQLAlchemy 2.x (synchronous + `psycopg[binary]`), Alembic (`transaction_per_migration=True`), Pydantic v2, pytest, Ruff, mypy, Docker Compose
- **Database Design**: Exactly **21 tables** in `public` plus private `qc_internal` schema:
  - UUID primary keys and UTC `TIMESTAMPTZ` timestamps across all core entities
  - Least-privilege DB role split: `vutto_migrator` (schema/object owner) vs `vutto_app` (unprivileged runtime role)
  - Append-only protection (`BEFORE UPDATE OR DELETE` + `BEFORE TRUNCATE` triggers + `REVOKE UPDATE, DELETE, TRUNCATE`) on historical/audit tables
  - Controlled source-record versioning (`refurb_parts`, `refurb_records`, `warranty_claims`) via `SECURITY DEFINER` correction functions (`public.correct_*`)
  - Controlled QC lifecycle transitions via `qc_internal` `SECURITY DEFINER` functions with canonical parent-first row locking
  - Commit-time `DEFERRABLE INITIALLY DEFERRED` assessment completeness, same-vehicle ownership, and inclusive `[installed_at, removed_at]` temporal validation
  - NULL-safe INR `NUMERIC(12, 2)` financial schema (`NULL` never silently converted to `0.00`)

### Security Trust Boundary Note

Human JWT identity authentication is **not resolved by PostgreSQL alone**: FastAPI validates the JWT and derives `current_user.id` over a shared `vutto_app` connection pool, while PostgreSQL `SECURITY DEFINER` functions independently verify actor existence, active status, and authorized role in `public.users`.

---

## Local Setup (Windows PowerShell)

### 1. Create and Activate Virtual Environment

```powershell
uv venv .venv --python 3.12
.\.venv\Scripts\Activate.ps1
uv pip install -e ".[dev]"
```

### 2. Configure Environment Variables

Copy `.env.example` to `.env` and replace all placeholder passwords and `JWT_SECRET_KEY` (`>= 32` characters):

```powershell
Copy-Item .env.example .env
```

Never commit `.env` (already excluded by `.gitignore`).

### 3. Start PostgreSQL 16 via Docker Compose

```powershell
docker-compose up -d --wait
docker-compose ps
```

*(Note: If your host Docker installation supports the Compose v2 plugin, `docker compose up -d --wait` also works.)*

### 4. Apply Initial Database Migration

```powershell
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\alembic.exe current
```

For an existing database, use Alembic migration history deliberately. Do not run downgrade base against a database containing data merely as a setup check.


### 5. Run the FastAPI Server

```powershell
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 6. Verify Health Endpoints

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health/live
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health/ready
```

- `GET /api/v1/health/live` returns `{"status":"alive"}` (`200 OK`) without querying PostgreSQL.
- `GET /api/v1/health/ready` returns `{"status":"ready","database":"connected"}` (`200 OK`) when PostgreSQL 16 is reachable, or `{"status":"not_ready","database":"unavailable"}` (`503 Service Unavailable`) when PostgreSQL is unreachable.

### 7. Local Initial-Admin Bootstrap (Development Only)

No default administrator credentials are committed to the repository. In `local` (or `test`) environments with zero existing `ADMIN` users, provide an explicit password meeting the policy (`12-128` characters with uppercase, lowercase, digit, and symbol) via `VUTTO_BOOTSTRAP_ADMIN_PASSWORD` (or interactive prompt):

```powershell
$env:VUTTO_BOOTSTRAP_ADMIN_PASSWORD = "<choose-strong-local-password>"
.\.venv\Scripts\python.exe -m app.cli bootstrap-admin --username local_admin --email local_admin@example.test
Remove-Item Env:VUTTO_BOOTSTRAP_ADMIN_PASSWORD
```

`bootstrap-admin` refuses execution when `APP_ENV` is `staging` or `production`, and refuses to run if an `ADMIN` account already exists.

---

## Verification Commands

```powershell
.\.venv\Scripts\pytest.exe
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\mypy.exe app migrations tests
```

All automated integration tests execute strictly against the isolated `vutto_qualityloop_test` database (`TEST_DATABASE_URL` / `TEST_MIGRATION_DATABASE_URL`), never against the development or production database.

---

## Current Milestone Scope & Limitations

- **Implemented (Milestones 1–2)**:
  - **Milestone 1**: Project scaffold, `.venv`, Docker Compose PostgreSQL 16 with `vutto_migrator`/`vutto_app` role bootstrap, all 21 SQLAlchemy 2.x models, `0001_initial_schema.py`, `0002_milestone1_dbre_invariants.py`, and `0003_milestone1_final_insert_guards.py` migrations, `/api/v1/health/live`, `/api/v1/health/ready`, and DBRE integration tests.
  - **Milestone 2**: Argon2id password hashing + policy validation, HS256 JWT issuance/verification (`sub`, `exp`, `iat`, `nbf`, `iss`, `aud`, `token_type`), DB-backed `get_current_user` & `require_roles` RBAC dependencies, `/api/v1/auth/login`, `/api/v1/auth/me`, ADMIN-only `/api/v1/users` lifecycle endpoints with concurrent last-admin locking, transactional `AuditService` + `/api/v1/audit-logs`, and local-only `bootstrap-admin` CLI.
- **Planned, not yet implemented (Milestones 3–10)**: Business domain API endpoints (vehicle registration, refurbishment lifecycle, warranty ingestion, attribution, repeat-failure intelligence, financial exposure, QC workflow, synthetic seed script).

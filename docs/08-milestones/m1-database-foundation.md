# M1 — Database Foundation

**Status:** `IMPLEMENTED` / `TESTED` | **Commit:** `5a371d4` | **Migrations:** `0001_initial_schema`, `0002_milestone1_dbre_invariants`, `0003_milestone1_insert_guards`

## Delivered Scope

- **Project & Infrastructure Scaffold**: Python 3.12+ `.venv`, `pyproject.toml`, Docker Compose `postgres:16-alpine` with `vutto_migrator`/`vutto_app` role bootstrap, synchronous SQLAlchemy 2.x + `psycopg` v3, Alembic `transaction_per_migration=True`.
- **21-Table Schema + `qc_internal`**: Complete ORM models (`app/models/*`) and DDL across identity, master data, refurbishment, warranty/evidence, attribution, INR `NUMERIC(12, 2)` finance, repeat-failure snapshots, and QC workflows.
- **Health Endpoints**: `GET /api/v1/health/live` and `GET /api/v1/health/ready` (`503` on DB failure).
- **DBRE Invariants (`0002`–`0003`)**:
  - `superseded_at` + deferrable composite self-FKs + `AFTER UPDATE` chain verifier (`fn_verify_source_supersession_chain`) preventing skips, branching, or cycles even for `vutto_migrator`.
  - Unconditional `fn_guard_versioned_source_insert()` preventing cyclic/superseded initial inserts and advancing `refurb_records`/`refurb_parts` v1 `created_at` strictly past `MAX(source_cutoff_at)`.
  - SipHash `pg_advisory_xact_lock` enforcing historical `source_event_id` uniqueness across all versions (`23505`) and immutable `payload_hash` (`42501`).
  - Vehicle `FOR SHARE` / `FOR NO KEY UPDATE` cutoff serialization and replay-safe `fn_verify_assessment_by_id(uuid)`.
  - `qc_internal.qc_*` `SECURITY DEFINER` lifecycle functions avoiding trigger lock inversion.

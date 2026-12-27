# Testing Strategy

Vutto QualityLoop maintains **`60` tests** across two tiers (`TESTED`):

| Tier | Files | Test Count | Focus |
| --- | --- | --- | --- |
| **Unit (`tests/unit/`)** | `test_config_and_roles.py` (6), `test_normalization.py` (4), `test_security.py` (11) | **21** | Config secret/URL guards, 21-table metadata parity, Argon2id/JWT claims, payload sanitizer, identifier normalization, `extra="forbid"` schemas, health failure mock |
| **PostgreSQL Integration (`tests/integration/`)** | `test_auth_rbac_audit.py` (8), `test_dbre_invariants.py` (11), `test_health_and_db.py` (4), `test_m4_migration_0005.py` (5), `test_schema_and_invariants.py` (4), `test_vehicles_vendors_parts.py` (7) | **39** | Live PG 16 privileges (`vutto_app` vs `vutto_migrator`), version chains, source idempotency races (`ThreadPoolExecutor`), vehicle cutoff locking, actor TOCTOU races, last-admin lockouts, deadlock `40P01` rollback, `0004` & `0005` upgrade/downgrade data preservation |

## Reported M4 Accepted Verification Baseline

> **Note**: During the independent M4 Migration `0005` acceptance audit (`6effe402319ae1ce66ef9393d9274dbe51173258`), the audit executed the full verification suite against `vutto_qualityloop_test` and reported:
> - `pytest -v`: **60 passed, 0 failed, 0 skipped, 6 warnings** (real PostgreSQL 16.16 using unprivileged `vutto_app`)
> - `ruff check .`: **All checks passed!**
> - `mypy app`: **Success: no issues found in 49 source files**
> - Note: In this documentation task itself, only `ruff check .` and `git diff --check` / read-only catalog checks are needed unless otherwise noted.

### Reported Warnings (`6` non-blocking deprecation warnings in M4 baseline)
1. `StarletteDeprecationWarning` (`httpx` with `starlette.testclient`) in FastAPI's `testclient.py` (`1x`).
2. `alembic.config` `DeprecationWarning` (`No path_separator found in configuration`) when test fixtures construct programmatic `Config(...)` without `version_path_separator` (`4x` across `test_01_bootstrap_local_admin_and_overwrite_protection` and `test_migration_0005_downgrade_and_reupgrade_preserves_data`).
3. `StarletteDeprecationWarning` (`HTTP_422_UNPROCESSABLE_ENTITY` alias) inside FastAPI telemetry/router (`1x`).

## Explicit Mocked vs. Live Scope
- **Only mocked test**: `test_health_ready_returns_503_when_postgres_unreachable` (unit + integration variants override `get_db` with a broken session or unreachable port `59999` to simulate DB outage).
- **All 38 other integration tests** execute directly against real PostgreSQL 16.16 (`vutto_qualityloop_test`) using unprivileged `vutto_app`.
- **Concurrency tests**: `ThreadPoolExecutor` multi-connection race tests exist for bootstrap admin, last-admin lifecycle, source corrections, historical `source_event_id` idempotency, vehicle-level cutoff locks, and same/cross-vehicle registration assignment (`test_auth_rbac_audit.py`, `test_dbre_invariants.py`, `test_vehicles_vendors_parts.py`). *(Concurrency between `warranty_claims` `INSERT` and `correct_refurb_record` is verified analytically from PostgreSQL 16 `FOR KEY SHARE` vs `FOR UPDATE` rules; not yet tested via `ThreadPoolExecutor` in `test_m4_migration_0005.py`.)*

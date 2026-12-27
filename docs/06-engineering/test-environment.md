# Test Environment & Database Isolation

Verified in [tests/conftest.py](../../tests/conftest.py) and [docker-compose.yml](../../docker-compose.yml).

## Mandatory `_test` Isolation Guard (`IMPLEMENTED`)

`test_urls` reads `TEST_DATABASE_URL` and `TEST_MIGRATION_DATABASE_URL` from `Settings` and calls `pytest.fail(...)` immediately if:
- Either URL is unset, OR
- `"_test"` is missing from either URL (`vutto_qualityloop_test`).

`migrated_test_db` (session-scoped fixture) resets `vutto_qualityloop_test` cleanly via `alembic downgrade base` followed by `alembic upgrade head`. It **never** connects to `vutto_qualityloop` (the development DB).

## `vutto_app` vs `vutto_migrator` Test Engines

- **`app_engine` / `app_session`**: Connects using `TEST_DATABASE_URL` as the actual unprivileged `vutto_app` PostgreSQL login role. All business API tests (`TestClient` with `get_db` override) and negative DML privilege checks run here.
- **`migrator_engine`**: Connects using `TEST_MIGRATION_DATABASE_URL` as `vutto_migrator`. Used solely for Alembic lifecycle fixtures, catalog inspections (`pg_proc`, `pg_trigger`, `pg_constraint`, `information_schema`), and confirming triggers still reject direct `UPDATE`/`DELETE` even from the table owner.

### Why `SET ROLE` Under Superuser Is Insufficient
Running tests as PostgreSQL `postgres` superuser (even with `SET ROLE vutto_app`) risks subtle mismatches around session ownership, role-switching bypasses (`RESET ROLE`), trigger security contexts, and connection-level privilege boundaries. Dedicated unprivileged `vutto_app` TCP connections prove real-world least-privilege enforcement (`TESTED`: `SET ROLE vutto_migrator` explicitly fails with `42501` in `test_dbre_invariants.py`).

## DDL Lock Hygiene During Migration Tests
In `test_migration_0005_downgrade_and_reupgrade_preserves_data`, both `app_engine.dispose()` and `migrator_engine.dispose()` are called before `command.downgrade(...)` and `command.upgrade(...)` so pooled test sessions do not hold table locks blocking `ACCESS EXCLUSIVE` DDL.

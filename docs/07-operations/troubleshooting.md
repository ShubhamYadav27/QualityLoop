# Troubleshooting Guide

## Common Issues & Diagnostics

### 1. Connection Timeout to `127.0.0.1:5432` from Sandboxed Tooling
- **Symptom**: `psycopg.OperationalError: connection to server at "127.0.0.1", port 5432 failed: Connection timed out`.
- **Cause**: Network access to `localhost:5432` is blocked inside restricted sandboxes, or Docker container `vutto-qualityloop-postgres` is stopped.
- **Check**: `docker ps --filter "name=vutto-qualityloop-postgres"` and run `docker-compose up -d --wait` if stopped.

### 2. SQLSTATE `42501` (`InsufficientPrivilege` / Append-Only Rejection)
- **Cause A**: Attempting `UPDATE` or `DELETE` via `vutto_app` on append-only tables (`audit_logs`, `service_events`, `claim_evidence`, assessments, pattern snapshots) or versioned source tables (`refurb_*`, `warranty_claims`). Use `public.correct_*` instead for source corrections.
- **Cause B**: Trigger or `SECURITY DEFINER` actor check rejected an inactive or unauthorized actor (`ADMIN`/`ANALYST` required for `public.correct_*`; `ADMIN`/`QC_REVIEWER` required for `qc_internal.qc_*`).

### 3. SQLSTATE `40P01` (`DeadlockDetected` → HTTP `409 Conflict`)
- **Cause**: Concurrent transactions contended on rows in conflicting order or concurrent updates hit PostgreSQL deadlock detection.
- **Resolution**: Services roll back cleanly and raise `ConcurrentConflictError` (`409`); safe for clients to retry after re-reading current state.

### 4. SQLSTATE `23505` (`UniqueViolation` → HTTP `409 Conflict`)
- **Cause**: Collision on `uq_vehicles_vehicle_code`, `ix_vehicles_vin_normalized_unique`, `ix_veh_reg_hist_unique_active_plate`, `uq_vendors_vendor_code`, `uq_parts_part_sku`, or `ix_warranty_claims_current_source_event_unique` (including historical claim versions).

### 5. Alembic Integration Test Lock Wait (`ALTER TABLE` Hang)
- **Cause**: Pooled SQLAlchemy connections (`app_engine` / `migrator_engine`) holding locks when `command.downgrade`/`upgrade` runs inside tests.
- **Fix Pattern**: Always call `app_engine.dispose()` and `migrator_engine.dispose()` after closing sessions prior to programmatic Alembic DDL (as implemented in `test_m4_migration_0005.py`).

### 6. Git `LF will be replaced by CRLF` Warning on Windows
- **Cause**: Repository files stored with LF while Windows working tree/tools write CRLF. Run `git diff --check` to ensure zero whitespace corruption.

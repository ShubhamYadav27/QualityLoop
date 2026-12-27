# Transaction Management & Concurrency Control

## Session & Transaction Ownership (`IMPLEMENTED`)

- Engine & session configuration ([app/db/session.py](../../app/db/session.py)): synchronous `psycopg` v3, `autoflush=False`, `autocommit=False`, `expire_on_commit=False`.
- Every service method owns its transaction (`db.commit()` / `db.rollback()`); `AuditService.record_event` only flushes inside the caller's transaction so domain mutations and audit entries succeed or roll back together (`TESTED` in `test_auth_rbac_audit.py` and `test_vehicles_vendors_parts.py`).

## Canonical Lock Ordering

To eliminate lock-inversion deadlocks across concurrent requests and PostgreSQL triggers:

| Workflow | Exact Lock Acquisition Order | Source |
| --- | --- | --- |
| **User Lifecycle (`PATCH /users/{id}`)** | Single sorted `SELECT ... FROM users WHERE (target OR actor OR active ADMINs) ORDER BY id ASC FOR UPDATE` | [user_service.py](../../app/services/user_service.py#L171-L187) |
| **User Provisioning (`POST /users`)** | `users(actor_id) FOR SHARE` → `INSERT user` → `AuditLog` | [user_service.py](../../app/services/user_service.py#L68-L104) |
| **Vehicle Registration (`POST /vehicles/{id}/registrations`)** | `users(actor_id) FOR SHARE` → `vehicles(vehicle_id) FOR UPDATE` → `vehicle_registration_history` update/insert → `vehicles` cache update | [vehicle_service.py](../../app/services/vehicle_service.py#L270-L355) |
| **Vendor / Part Update** | `users(actor_id) FOR SHARE` → `vendors(id)` or `parts(id) FOR UPDATE` | [vendor_service.py](../../app/services/vendor_service.py), [part_service.py](../../app/services/part_service.py) |
| **Source Correction (`public.correct_*`)** | `users(actor_id) FOR SHARE` (in `correct_warranty_claim`) → `vehicles(old_vid, new_vid ORDER BY id) FOR UPDATE` → target source row `FOR UPDATE` → (`refurb_parts` ordered by `id` in `correct_refurb_record`, or `refurb_records FOR SHARE` in `correct_warranty_claim`) | [0002](../../migrations/versions/0002_milestone1_dbre_invariants.py), [0004](../../migrations/versions/0004_milestone3_integrity_hardening.py), [0005](../../migrations/versions/0005_m4_traceability_hardening.py) |
| **Warranty Claim v1 `INSERT` Trigger** | `pg_advisory_xact_lock(hashtextextended(source_event_id, 1..2))` → `vehicles(vehicle_id) FOR KEY SHARE` (when `refurb_record_id IS NOT NULL`) → lock-free `SELECT` on `refurb_records` | [0005](../../migrations/versions/0005_m4_traceability_hardening.py#L281-L362) |
| **Refurb `v1` `INSERT` Trigger** | `vehicles(vehicle_id) FOR NO KEY UPDATE` (conflicts with assessment `FOR SHARE`, serializing cutoff calculation) | [0003](../../migrations/versions/0003_milestone1_final_insert_guards.py) |
| **Assessment Cutoff Lock (Planned M5)** | `fn_lock_vehicle_for_assessment(vehicle_id)` / `fn_guard_assessment_insert()` acquires `vehicles(vehicle_id) FOR SHARE` before reading `MAX(created_at)` and stamping `source_cutoff_at` | [0002](../../migrations/versions/0002_milestone1_dbre_invariants.py#L864-L920) |
| **QC Lifecycle (`qc_internal.qc_*`)** | Parent `qc_prevention_rules(rule_id) FOR UPDATE` → `qc_rule_versions FOR UPDATE` (direct `UPDATE` by `vutto_app` blocked; mutates exclusively through `qc_internal`) | [0001](../../migrations/versions/0001_initial_schema.py), [0002](../../migrations/versions/0002_milestone1_dbre_invariants.py) |

## Advisory Locks, Uniqueness & SQLSTATE Handling

- **Bootstrap Admin Lock**: `app.cli.bootstrap_local_admin` uses `pg_advisory_xact_lock(1448432724, 1)` to serialize concurrent CLI runs without race duplicates (`TESTED`).
- **Historical `source_event_id` Advisory Lock**: `fn_guard_versioned_source_insert()` hashes `NEW.source_event_id` into two 31-bit keys via `hashtextextended` (`pg_advisory_xact_lock`) and raises SQLSTATE `23505` on `ix_warranty_claims_current_source_event_unique` if any current **or historical** claim version already owns that key (`TESTED` in `test_dbre_invariants.py`).
- **Constraint-Scoped `23505` Mapping**: `VehicleService`, `VendorService`, and `PartService` use [app/services/pg_errors.py](../../app/services/pg_errors.py) `extract_pg_error_info(exc)` to inspect `(sqlstate, constraint_name)` rather than catching generic `IntegrityError` broadly.
- **Deadlock Handling (`40P01`)**: `is_deadlock_error(exc)` maps PostgreSQL `40P01` to `ConcurrentConflictError` → HTTP `409 Conflict` without leaving partial state (`TESTED` in `test_vehicles_vendors_parts.py`).

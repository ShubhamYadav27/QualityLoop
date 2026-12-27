# M4 — Migration `0005_m4_traceability_hardening`

**Status:** `ACCEPTED — M4 MIGRATION 0005` | **Commit:** `6effe402319ae1ce66ef9393d9274dbe51173258`

## Verified Database Hardening Changes
1. **Append-Only `service_events` & `claim_evidence`**: Revoked table/column `UPDATE` privileges from `vutto_app, PUBLIC` (`relacl = ar`), and attached `fn_prevent_update_or_delete()` and `fn_prevent_truncate()` triggers (`42501`).
2. **Normalized Code CHECKs**: Added `ck_service_events_event_type_norm`, `ck_claim_evidence_evidence_type_norm`, and NULL-preserving `ck_claim_evidence_part_category_norm` enforcing `^[A-Z0-9_]+$` with `!~ '[[:space:][:cntrl:]]'`.
3. **Claim Intake Guard (`fn_guard_versioned_source_insert`)**: Requires v1 claims to start `OPEN`; when `refurb_record_id` is supplied, locks `vehicles(vehicle_id) FOR KEY SHARE` (compatible with `vutto_app` grants and `correct_refurb_record()`'s `vehicles FOR UPDATE` lock order), then verifies `refurb_records` exists (`23503`), matches `vehicle_id` (`23514`), and is current (`23514`).
4. **Hardened `correct_warranty_claim(...)`**: Enforces `OPEN → UNDER_REVIEW → CLOSED` state machine (while allowing same-status corrections including `CLOSED → CLOSED`), rejects `vehicle_id` changes if an assessment exists on **any** version sharing `logical_claim_id`, validates supplied/retained `refurb_record_id`, and writes complete before/after JSONB snapshots (`status`, `vehicle_id`, `refurb_record_id`, `failure_category`, `failure_occurred_at`, `logical_claim_id`, `record_version`).
5. **Reversible Downgrade**: Removes only `0005` constraints/triggers (no `CASCADE`), restores `UPDATE` on `service_events`/`claim_evidence`, and restores pre-0005 `fn_guard_versioned_source_insert` (`0003`) and `correct_warranty_claim` (`0002`) verbatim.

## Independent Audit Verification Result (Reported)
- `pytest -v` (isolated `vutto_qualityloop_test`, unprivileged `vutto_app`): **60 passed, 0 failed, 0 skipped, 6 warnings**.
- `ruff check .`: **All checks passed!** | `mypy app`: **Success: no issues found in 49 source files**.
- PostgreSQL `16.16`, `21` application tables intact.

## Documented Low/Informational Audit Notes
- Multi-connection concurrency between `INSERT warranty_claims` (`FOR KEY SHARE`) and `correct_refurb_record` (`FOR UPDATE`) was verified analytically rather than via a dedicated `ThreadPoolExecutor` test in `test_m4_migration_0005.py`.
- [app/models/warranty.py](../../app/models/warranty.py) CHECK constraints and M4 Phase B child-write currentness locks remain deferred to M4 Phase B; `cost_entries` remains deferred to M6.

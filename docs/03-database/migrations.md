# Alembic Migrations (0001–0005)

## Linear Migration Chain

```text
<base>
  └─▶ 0001_initial_schema            (migrations/versions/0001_initial_schema.py)
        └─▶ 0002_milestone1_dbre_invariants    (migrations/versions/0002_milestone1_dbre_invariants.py)
              └─▶ 0003_milestone1_insert_guards   (migrations/versions/0003_milestone1_final_insert_guards.py)
                    └─▶ 0004_m3_integrity_hardening    (migrations/versions/0004_milestone3_integrity_hardening.py)
                          └─▶ 0005_m4_traceability_hardening  [HEAD] (migrations/versions/0005_m4_traceability_hardening.py)
```

## Revision Inventory

| Revision ID | Down Revision | Summary of Changes |
| --- | --- | --- |
| `0001_initial_schema` | `None` | Creates all 21 tables, `qc_internal` schema, base CHECKs/FKs/partial unique indexes, `fn_prevent_*`, `qc_internal.qc_*` procedures, initial `correct_*`, and `vutto_app` grants |
| `0002_milestone1_dbre_invariants` | `0001_initial_schema` | Adds `superseded_at` and `source_cutoff_at` (`clock_timestamp()` defaults), composite same-logical self-FKs + `AFTER UPDATE` chain verifier triggers, SipHash advisory-lock `source_event_id` idempotency, vehicle-first locking, and replay-safe `fn_verify_assessment_by_id` |
| `0003_milestone1_insert_guards` | `0002_milestone1_dbre_invariants` | Unconditionally prevents direct cycle/superseded inserts across all roles (including `vutto_migrator`) and enforces DB-assigned `created_at` past committed cutoffs on v1 `refurb_records`/`refurb_parts` |
| `0004_m3_integrity_hardening` | `0003_milestone1_insert_guards` | Adds `ck_refurb_parts_removal_consistency`, hardens `correct_refurb_part` removal resolution, adds `vehicle_registration_history` `BEFORE INSERT` & `BEFORE UPDATE` immutability guards |
| `0005_m4_traceability_hardening` | `0004_m3_integrity_hardening` | Revokes `UPDATE` and adds append-only/no-truncate triggers on `service_events` & `claim_evidence`, adds `[A-Z0-9_]+` CHECKs, enforces v1 `OPEN` + `refurb_record_id` vehicle/currentness on claim inserts, hardens `correct_warranty_claim` (`OPEN → UNDER_REVIEW → CLOSED`, refurb validation, cross-version attribution lock, full JSONB audit diff) |

## Migration Configuration & Downgrade Safety

- **Migrator Engine**: [migrations/env.py](../../migrations/env.py) prefers `MIGRATION_DATABASE_URL` (`vutto_migrator`) unless overridden by `sqlalchemy.url` (used by `tests/conftest.py` for `*_test`).
- **Transactional DDL**: `transaction_per_migration=True` guarantees pre-migration `DO $$` data audits roll back atomically if existing data violates new constraints.
- **Downgrade Fidelity**: `0005` downgrade drops only its 4 triggers and 3 CHECK constraints (no `CASCADE`), restores `UPDATE` on `service_events` and `claim_evidence` for `vutto_app`, and restores exact pre-0005 `fn_guard_versioned_source_insert` (`0003`) and `correct_warranty_claim` (`0002`) bodies with original ownership and ACLs (`TESTED` in `test_m4_migration_0005.py`).
- **Immutability Rule**: Once committed/applied, prior migrations (`0001`–`0005`) must never be edited; future schema changes require a new revision.

# M4 Phase A — Refurbishment Application Layer Plan

> **Status: `PLANNED` (`NOT IMPLEMENTED`)**. None of the endpoints, schemas, or services below exist yet in `app/`.

## Planned Scope
1. **Refurbishment Job APIs (`refurb_records`)**:
   - Create v1 refurbishment jobs (`POST /api/v1/refurbishments` or `/vehicles/{id}/refurbishments`) starting `IN_PROGRESS` / `COMPLETED` (`started_at`, optional `completed_at >= started_at`, `facility_code`).
   - Read single refurbishment job and paginated list with vehicle/status filters.
   - Controlled correction/completion workflow wrapping `public.correct_refurb_record(...)` (`ADMIN`/`ANALYST`, non-blank `correction_reason`).
2. **Installed & Removed Parts APIs (`refurb_parts`)**:
   - Install part onto a current refurbishment job (`part_id`, optional `vendor_id`, optional normalized `serial_no`/`batch_no`, `installed_at`).
   - Remove or correct installed part wrapping `public.correct_refurb_part(...)` (`0004` non-blank `removal_reason` when `removed_at` set, `removed_at >= installed_at`).
   - Handle `ix_refurb_parts_active_serial_unique` (`23505` → `409 Conflict`), `P0002` (`404`), `P0003` (`409` superseded), and `40P01` deadlocks.
3. **Security, Locking & Audit**:
   - Reuse `require_roles(SOURCE_CORRECTION_ROLES)` for writes and `get_current_user` for reads.
   - Acquire `users FOR SHARE` (`lock_and_verify_write_actor`) first; align lock order with `vehicles`.
   - Record atomic `AuditService` entries on v1 writes (`REFURB_RECORD_CREATED`, `REFURB_PART_INSTALLED`), relying on `correct_refurb_*` atomic SQL audit entries for `v2+`.
4. **Verification**:
   - Unprivileged `vutto_app` integration tests covering version chains, removal consistency, active serial collisions, actor TOCTOU races, and post-assessment cutoff audit triggers.

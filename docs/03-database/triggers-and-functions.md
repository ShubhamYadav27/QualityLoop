# Triggers & Database Functions

Verified against live PostgreSQL 16.16 catalog (`42` user triggers on `public` tables, `25` functions across `public` and `qc_internal`, all owned by `vutto_migrator` with explicit `search_path`).

## Stored Procedures (`EXECUTE` Granted to `vutto_app`)

| Schema.Function | Security | `search_path` | Purpose |
| --- | --- | --- | --- |
| `public.correct_refurb_part` (13 args) | `SECURITY DEFINER` | `pg_catalog, public` | Locks vehicles (asc UUID) → `refurb_parts FOR UPDATE`; validates non-blank removal reason (`0004`); supersedes row & writes `REFURB_PART_CORRECTED` audit |
| `public.correct_refurb_record` (9 args) | `SECURITY DEFINER` | `pg_catalog, public` | Locks vehicles → `refurb_records`; supersedes job and cascades active child `refurb_parts`; writes `REFURB_RECORD_CORRECTED` audit |
| `public.correct_warranty_claim` (9 args) | `SECURITY DEFINER` | `pg_catalog, public` | Locks actor `FOR SHARE` → vehicles → `warranty_claims` → `refurb_records`; enforces `OPEN → UNDER_REVIEW → CLOSED`, post-attribution vehicle lock, refurb checks, full JSONB diff (`0005`) |
| `public.fn_lock_vehicle_for_assessment(uuid)` | `SECURITY INVOKER` | `pg_catalog, public` | Locks `vehicles FOR SHARE` before evaluation (`M5`) |
| `public.fn_get_assessment_source_parts(uuid)` | `SECURITY INVOKER` | `pg_catalog, public` | SQL `STABLE` replay query returning vehicle `refurb_parts` valid at `source_cutoff_at` |
| `public.fn_verify_assessment_by_id(uuid)` | `SECURITY INVOKER` | `pg_catalog, public` | Verifies 1-to-1 link completeness against `fn_get_assessment_source_parts` and inclusive temporal eligibility `[installed_at, removed_at]` |
| `qc_internal.qc_decide_rule_version` (7 args) | `SECURITY DEFINER` | `pg_catalog, qc_internal` | Locks parent rule `FOR UPDATE` → version; records `APPROVED`/`REJECTED` in `qc_rule_approvals` + optional activation (`QC_REVIEWER`/`ADMIN` only) |
| `qc_internal.qc_activate_approved_version` (5 args) | `SECURITY DEFINER` | `pg_catalog, qc_internal` | Activates an `APPROVED` version (`ADMIN`/`QC_REVIEWER`) |
| `qc_internal.qc_deactivate_active_version` (4 args) | `SECURITY DEFINER` | `pg_catalog, qc_internal` | Clears `current_active_version_id` and optionally retires previous active version |
| `qc_internal.qc_retire_version` (4 args) | `SECURITY DEFINER` | `pg_catalog, qc_internal` | Retires a version only when not referenced as active |

## Triggers (`42` Total Enabled Triggers, `tgenabled = 'O'`)

- **Append-Only (`18` triggers across `9` tables)**: `trg_*_immutable` (`BEFORE UPDATE OR DELETE` → `fn_prevent_update_or_delete()`) + `trg_*_no_truncate` (`BEFORE TRUNCATE` → `fn_prevent_truncate()`) on `audit_logs`, `service_events`, `claim_evidence`, `claim_attribution_assessments`, `claim_part_links`, `pattern_detection_runs`, `failure_pattern_snapshots`, `pattern_evidence`, `qc_rule_approvals`.
- **Versioned Source Guards (`13` triggers across `refurb_records`, `refurb_parts`, `warranty_claims`)**:
  - `trg_*_insert_guard` (`BEFORE INSERT` → `fn_guard_versioned_source_insert()`)
  - `trg_*_dml_guard` (`BEFORE UPDATE OR DELETE` → `fn_guard_versioned_source_dml()`)
  - `trg_*_verify_chain` (`AFTER UPDATE DEFERRABLE INITIALLY DEFERRED` → `fn_verify_source_supersession_chain()`)
  - `trg_*_no_truncate` (`BEFORE TRUNCATE` → `fn_prevent_truncate()`)
  - Plus `trg_refurb_parts_post_assessment_audit` (`AFTER INSERT` → `fn_audit_part_added_after_assessment()`, `SECURITY DEFINER`).
- **Assessment Commit Verification (`3` triggers)**: `trg_assessments_insert_guard`, `trg_assessments_verify_commit` (`DEFERRABLE`), `trg_links_verify_assessment_commit` (`DEFERRABLE`).
- **Vehicle Registration Guards (`2` triggers, `0004`)**: `trg_vehicle_registration_history_guard_insert`, `trg_vehicle_registration_history_guard_update`.
- **QC Lifecycle Guards (`6` triggers)**: `trg_qc_rules_initial_insert`, `trg_qc_prevention_rules_active_version`, `trg_qc_rules_no_truncate`, `trg_qc_versions_initial_insert`, `trg_qc_rule_versions_guard`, `trg_qc_versions_no_truncate`.

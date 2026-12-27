# Terminology Glossary

| Term | Exact Repository Meaning |
| --- | --- |
| **Logical Identity (`logical_*_id`)** | Stable UUID linking all immutable versions (`record_version = 1, 2, ...`) of one logical `RefurbRecord` (`logical_refurb_id`), `RefurbPart` (`logical_part_install_id`), or `WarrantyClaim` (`logical_claim_id`). For v1, `logical_*_id = id`. |
| **Versioned Source Table** | `refurb_records`, `refurb_parts`, or `warranty_claims` — immutable business facts per row version, superseded exclusively via `public.correct_*` `SECURITY DEFINER` procedures (`DATABASE-ENFORCED`). |
| **Append-Only Table** | Table protected by `fn_prevent_update_or_delete()` (`BEFORE UPDATE OR DELETE`) and `fn_prevent_truncate()` (`BEFORE TRUNCATE`), plus `UPDATE`/`DELETE`/`TRUNCATE` privilege revocation (`audit_logs`, `service_events`, `claim_evidence`, `claim_attribution_assessments`, `claim_part_links`, `pattern_detection_runs`, `failure_pattern_snapshots`, `pattern_evidence`, `qc_rule_approvals`). |
| **`source_cutoff_at`** | Database-assigned (`clock_timestamp()`) cutoff stamped on `claim_attribution_assessments` at insert; determines the exact historical `refurb_records` and `refurb_parts` versions visible to `fn_get_assessment_source_parts(uuid)`. |
| **`source_event_id`** | Caller-supplied intake idempotency key on `warranty_claims` (`1..128` non-whitespace chars), enforced historically unique across all claim versions by `fn_guard_versioned_source_insert()` using a 2-key SipHash `pg_advisory_xact_lock`. |
| **`payload_hash`** | SHA-256 hex digest (`VARCHAR(64)`) of the original claim intake payload, preserved immutably across claim corrections (`42501` if altered on successor versions). |
| **Actor Revalidation (`FOR SHARE`)** | Re-locking the authenticated `public.users` row inside the write transaction (`lock_and_verify_write_actor` or SQL `FOR SHARE`) to prevent actor TOCTOU races if an `ADMIN` demotes or deactivates the caller mid-request. |
| **Tri-State Compatibility** | `MATCHED` (verified compatible), `INCOMPATIBLE` (verified incompatible), or `UNKNOWN` (metadata absent or unverified; never treated silently as `MATCHED`). (`DATABASE-ENFORCED` on `claim_part_links`). |
| **Evidence Strength** | Hierarchical observation strength on `claim_part_links`: `SERIAL_EXACT`, `PART_SKU_EXACT`, `BATCH_EXACT`, `CATEGORY_EVIDENCE`, `NONE`. Only `SERIAL_EXACT` / `PART_SKU_EXACT` may support `HIGH` confidence. |
| **`vutto_migrator` vs `vutto_app`** | Schema/function owner (`vutto_migrator`, runs Alembic migrations) vs unprivileged runtime DB role (`vutto_app`, used by FastAPI and integration tests). |
| **`qc_internal`** | Private PostgreSQL schema owned by `vutto_migrator` housing the 4 `SECURITY DEFINER` QC lifecycle procedures (`qc_decide_rule_version`, `qc_activate_approved_version`, `qc_deactivate_active_version`, `qc_retire_version`). |

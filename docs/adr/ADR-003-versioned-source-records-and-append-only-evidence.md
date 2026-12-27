# ADR-003: Versioned Source Correction & Append-Only Evidence/Audit Tables

- **Status**: Documented from existing implementation (`M1`–`M4 Migration 0005`)

## Context
Workshop installations, refurbishment jobs, and warranty claims sometimes need legitimate corrections (e.g., recording `removed_at` or transitioning `OPEN → UNDER_REVIEW → CLOSED`), while historical audit logs, diagnostic evidence, assessments, and snapshots must never be rewritten retroactively.

## Decision
Model `refurb_records`, `refurb_parts`, and `warranty_claims` as append-only version chains keyed by `(logical_*_id, record_version)` superseded only via `public.correct_*`, while hardening `audit_logs`, `service_events`, `claim_evidence`, `claim_attribution_assessments`, `claim_part_links`, `pattern_*`, and `qc_rule_approvals` as strictly append-only (`BEFORE UPDATE OR DELETE` + `BEFORE TRUNCATE` triggers + revoked `UPDATE`).

## Consequences
- Preserves exact pre-correction facts and allows point-in-time replay via `source_cutoff_at` and `fn_get_assessment_source_parts(uuid)`.
- Increases read-query complexity for versioned claims (`logical_claim_id` aggregation).

## References
- [0002](../../migrations/versions/0002_milestone1_dbre_invariants.py), [0003](../../migrations/versions/0003_milestone1_final_insert_guards.py), [0004](../../migrations/versions/0004_milestone3_integrity_hardening.py), [0005](../../migrations/versions/0005_m4_traceability_hardening.py)

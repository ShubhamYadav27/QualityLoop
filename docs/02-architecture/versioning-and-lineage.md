# Versioning, Immutability & Lineage Model

Vutto QualityLoop divides tables into three mutability tiers (`DATABASE-ENFORCED`):

## 1. Strictly Append-Only Tables (9 Tables)
Protected by `trg_*_immutable` (`fn_prevent_update_or_delete()`) and `trg_*_no_truncate` (`fn_prevent_truncate()`), with `UPDATE`, `DELETE`, and `TRUNCATE` privileges revoked from `vutto_app`:
- `audit_logs`
- `service_events` *(hardened in Migration `0005`)*
- `claim_evidence` *(hardened in Migration `0005`)*
- `claim_attribution_assessments`
- `claim_part_links`
- `pattern_detection_runs`
- `failure_pattern_snapshots`
- `pattern_evidence`
- `qc_rule_approvals`

## 2. Versioned Source Tables (3 Tables)
`refurb_records`, `refurb_parts`, and `warranty_claims` never mutate business columns in place (`fn_guard_versioned_source_dml()` rejects `DELETE` and rejects direct `UPDATE` by `vutto_app`).

### Chain Invariants (`0002`–`0005`)
- Initial `record_version = 1` sets `logical_*_id = id`, `is_current = true`, `superseded_by_id = NULL`, `superseded_at = NULL`, `correction_reason = NULL`.
- Successors (`record_version = N + 1`) are created exclusively by `public.correct_refurb_record`, `public.correct_refurb_part`, or `public.correct_warranty_claim` (`SECURITY DEFINER`, `ADMIN`/`ANALYST` only, non-blank `p_reason`), preserving `logical_*_id`, advancing `created_at` strictly past any committed `claim_attribution_assessments.source_cutoff_at` on the vehicle, and writing an atomic audit record.
- Deferrable self-FK `fk_*_superseded_by_same_logical` + `AFTER UPDATE` constraint trigger `fn_verify_source_supersession_chain()` block version skips, branching (`uq_*_superseded_by_id`), cycles, and cross-logical pointers even for `vutto_migrator`.

## 3. Historical Foreign-Key Preservation & Claim Child Lineage (`IMPORTANT`)

All downstream child tables reference a concrete version primary key `warranty_claims(id)` (`ON DELETE RESTRICT`):
- `service_events.warranty_claim_id`
- `claim_evidence.warranty_claim_id`
- `cost_entries.warranty_claim_id`
- `claim_attribution_assessments.warranty_claim_id`
- `claim_part_links.warranty_claim_id`
- `pattern_evidence.warranty_claim_id`

When `correct_warranty_claim` supersedes claim `v1` → `v2` (for example during `OPEN → UNDER_REVIEW → CLOSED`), **historical child foreign keys are NOT rewritten or redirected** (`v1` children stay pointing to `v1.id`).

### Mandatory Rules for Future M4 Phase B Services (`PLANNED` / `NOT IMPLEMENTED`)
1. **Claim Lineage Read Contract**:
   - Resolve the supplied `claim_id` or `claim_code` to `warranty_claims.logical_claim_id`.
   - Retrieve all `warranty_claims.id` versions sharing that `logical_claim_id`.
   - Query `service_events`, `claim_evidence`, `cost_entries`, `claim_attribution_assessments`, and `pattern_evidence` where `warranty_claim_id IN (<all version IDs>)`.
   - Present the active claim state (`is_current = true`) separately from historical child provenance (retaining the exact `warranty_claim_id` version each child was attached to), and never count multiple versions as separate logical claims.
2. **Child Write Currentness Safeguard**:
   - PostgreSQL FKs do not block inserting a new `service_events` or `claim_evidence` row against a superseded `warranty_claims.id`. M4 Phase B write services **must** lock the target `warranty_claims` row (`FOR SHARE` or `FOR UPDATE`) and verify `is_current = true` inside the transaction before inserting child rows.
   - *(Note: Migration `0005` established DB-level append-only & lifecycle protections; these M4 Phase B application endpoints are NOT yet implemented.)*

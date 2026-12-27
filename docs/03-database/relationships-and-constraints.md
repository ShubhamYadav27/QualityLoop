# Relationships & Constraints

## Foreign Key Discipline

All application foreign keys use `ON DELETE RESTRICT`—there are **no cascading deletes** (`ON DELETE CASCADE`) anywhere in the schema (`DATABASE-ENFORCED`).

### Composite Foreign Keys Enforcing Cross-Table Scope
- `claim_evidence`: `fk_claim_evidence_service_event_claim (service_event_id, warranty_claim_id)` → `service_events(id, warranty_claim_id)` prevents attaching a service event from Claim A to Evidence on Claim B (`TESTED` in `test_schema_and_invariants.py`).
- `claim_part_links`: `fk_claim_part_links_assessment_claim (assessment_id, warranty_claim_id)` → `claim_attribution_assessments(id, warranty_claim_id)` prevents linking candidate parts across different claims.
- `pattern_evidence`: `fk_pattern_evidence_link_claim (claim_part_link_id, warranty_claim_id)` → `claim_part_links(id, warranty_claim_id)`.
- `qc_prevention_rules`: `fk_qc_prevention_rules_active_version_same_rule (current_active_version_id, id)` → `qc_rule_versions(id, rule_id)` guarantees an active pointer can only point to a version belonging to the **same** rule.
- `refurb_records`, `refurb_parts`, `warranty_claims`: `DEFERRABLE INITIALLY DEFERRED` self-FK `(superseded_by_id, logical_*_id)` → `(id, logical_*_id)` guarantees same-logical-entity supersession at commit time (`0002`).

## Temporal & Consistency Constraints (`DATABASE-ENFORCED`)

| Table | Constraint | Rule |
| --- | --- | --- |
| `vehicle_registration_history` | `ck_veh_reg_hist_effective_window` | Active rows have `effective_to IS NULL`; closed rows have `effective_to >= effective_from` |
| `refurb_records` | `ck_refurb_records_completed_after_started` | `completed_at IS NULL OR completed_at >= started_at` |
| `refurb_parts` | `ck_refurb_parts_removed_after_installed` | `removed_at IS NULL OR removed_at >= installed_at` |
| `refurb_parts` | `ck_refurb_parts_removal_consistency` (`0004`) | `removed_at IS NULL` iff `removal_reason IS NULL`; non-NULL `removed_at` requires non-blank `removal_reason` |
| `warranty_claims` | `ck_warranty_claims_reported_after_failure` | `reported_at >= failure_occurred_at` |
| `service_events` | `ck_service_events_event_type_norm` (`0005`) | `event_type ~ '^[A-Z0-9_]+$' AND !~ '[[:space:][:cntrl:]]'` |
| `claim_evidence` | `ck_claim_evidence_*` (`0001`, `0005`) | Serial, batch, SKU trimmed uppercase (`0001`); `evidence_type` and optional `target_part_category` match `^[A-Z0-9_]+$` (`0005`) |
| `claim_part_links` | `ck_claim_part_links_*` (10 CHECKs) | NULL-safe policy matrix: `CATEGORY_EVIDENCE` & `BATCH_EXACT` always require review and can never be `HIGH`; `INCOMPATIBLE` / `NONE` capped at `LOW` + review when `CANDIDATE`/`AMBIGUOUS`; `UNKNOWN` compatibility can never be `HIGH`; `HIGH` requires `CANDIDATE` + `SERIAL_EXACT`/`PART_SKU_EXACT` + `MATCHED` + non-competing + `requires_human_review = false` |
| `cost_entries` | `ck_cost_entries_status_amount` | `KNOWN` requires `amount_inr >= 0`; `MISSING`/`PENDING_ASSESSMENT` requires `amount_inr IS NULL` (`INR` only) |

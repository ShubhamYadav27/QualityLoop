# ADR-004: Historical Foreign-Key Preservation & `logical_claim_id` Lineage Reads

- **Status**: Documented from existing implementation (`M1`, `M4 Migration 0005`)

## Context
`service_events`, `claim_evidence`, `cost_entries`, `claim_attribution_assessments`, `claim_part_links`, and `pattern_evidence` hold foreign keys to `warranty_claims(id)` (a specific immutable claim version UUID). Superseding claim `v1 → v2` creates a new UUID `v2.id` without rewriting child FKs (and Migration `0005` made `service_events` and `claim_evidence` append-only).

## Decision
Never rewrite or redirect historical child FKs during `correct_warranty_claim()`. Instead, preserve exact version attachment on child tables, require future M4 Phase B claim-detail/aggregate reads to resolve `logical_claim_id` across all versions, and require future M4 Phase B child writes to lock and verify `warranty_claims.is_current = true`.

## Consequences
- Zero FK rewrites on immutable/append-only tables and exact provenance of which claim version an observation occurred under.
- Future M4–M7 queries must never filter solely `WHERE warranty_claim_id = current_claim.id` when aggregating child records.

## References
- [0005_m4_traceability_hardening.py](../../migrations/versions/0005_m4_traceability_hardening.py), [test_m4_migration_0005.py](../../tests/integration/test_m4_migration_0005.py#L504-L531)

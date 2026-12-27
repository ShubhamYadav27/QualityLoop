# ADR-006: Deterministic Evidence Matching Separated from Causal Claims

- **Status**: Documented from existing implementation (`M1`, `0001`–`0002`, [app/models/attribution.py](../../app/models/attribution.py))

## Context
Linking a warranty failure back to a refurbishment part involves incomplete vendor data, absent compatibility tables, non-unique batch numbers, or multiple competing parts in the same failure category. Treating correlation or category overlap as proven root cause would create false certainty.

## Decision
Separate raw evidence (`claim_evidence`, which has no FK to `refurb_parts`) from evaluation snapshots (`claim_attribution_assessments` + `claim_part_links`), encode mandatory non-causation `causal_disclaimer` text, enforce tri-state compatibility (`MATCHED | INCOMPATIBLE | UNKNOWN`), and constrain `claim_part_links` with 10 NULL-safe CHECK rules capping `CATEGORY_EVIDENCE` / `BATCH_EXACT` / `UNKNOWN` below `HIGH` and forcing `requires_human_review = true`.

## Consequences
- Deterministic attribution outcomes are database-verifiable (`TESTED` in `test_schema_and_invariants.py`) and never fabricate statistical probabilities or causal proof.
- Planned M5 application logic must implement full set-based evaluation matching `fn_verify_assessment_by_id(uuid)`.

## References
- [app/models/attribution.py](../../app/models/attribution.py), [app/models/warranty.py](../../app/models/warranty.py), [0002](../../migrations/versions/0002_milestone1_dbre_invariants.py)

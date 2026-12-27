# Architecture Decision Records (ADRs)

Each ADR below is **Documented from existing implementation** (`M1`–`M4 Migration 0005` baseline at `6effe402319ae1ce66ef9393d9274dbe51173258`).

| ADR | Title | Status |
| --- | --- | --- |
| [ADR-001](ADR-001-modular-monolith-and-sync-postgres.md) | Modular Monolith with Synchronous SQLAlchemy & PostgreSQL 16 | Documented from existing implementation |
| [ADR-002](ADR-002-least-privilege-db-roles-and-security-definer.md) | Least-Privilege DB Role Split & `SECURITY DEFINER` Mutation Boundaries | Documented from existing implementation |
| [ADR-003](ADR-003-versioned-source-records-and-append-only-evidence.md) | Versioned Source Correction & Append-Only Evidence/Audit Tables | Documented from existing implementation |
| [ADR-004](ADR-004-historical-fk-preservation-and-logical-claim-lineage.md) | Historical Foreign-Key Preservation & `logical_claim_id` Lineage Reads | Documented from existing implementation |
| [ADR-005](ADR-005-application-layer-actor-validation-over-shared-pool.md) | Application-Layer JWT Identity & Transactional `FOR SHARE` Locking Over Shared DB Pool | Documented from existing implementation |
| [ADR-006](ADR-006-evidence-vs-attribution-and-non-causation.md) | Deterministic Evidence Matching Separated from Causal Claims | Documented from existing implementation |

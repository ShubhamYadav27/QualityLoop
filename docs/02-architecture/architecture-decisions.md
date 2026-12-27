# Architecture Decisions Overview

Architectural decisions derived from the implemented repository and database migrations are recorded formally in [docs/adr/](../adr/README.md):

- [ADR-001 — Modular Monolith with Synchronous FastAPI & PostgreSQL 16](../adr/ADR-001-modular-monolith-and-sync-postgres.md)
- [ADR-002 — Least-Privilege DB Role Split & `SECURITY DEFINER` Mutation Boundaries](../adr/ADR-002-least-privilege-db-roles-and-security-definer.md)
- [ADR-003 — Versioned Source Correction & Append-Only Evidence/Audit Tables](../adr/ADR-003-versioned-source-records-and-append-only-evidence.md)
- [ADR-004 — Historical Foreign-Key Preservation & `logical_claim_id` Lineage Reads](../adr/ADR-004-historical-fk-preservation-and-logical-claim-lineage.md)
- [ADR-005 — Application-Layer JWT Actor Validation & Transactional `FOR SHARE` Locking Over Shared DB Pool](../adr/ADR-005-application-layer-actor-validation-over-shared-pool.md)
- [ADR-006 — Deterministic Evidence Matching Separated from Causal Claims](../adr/ADR-006-evidence-vs-attribution-and-non-causation.md)

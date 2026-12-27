# Milestone Status Overview

**Current Git Baseline**: `main` @ `6effe402319ae1ce66ef9393d9274dbe51173258` | **Live Alembic Head**: `0005_m4_traceability_hardening`

| Milestone | Scope | Git Commit(s) | Migration(s) | Status |
| --- | --- | --- | --- | --- |
| **M1** | Database foundation, 21 tables, role split, version chains, source idempotency, assessment cutoffs, health probes | `5a371d4` | `0001`, `0002`, `0003` | `IMPLEMENTED` / `TESTED` |
| **M2** | Argon2id password hashing, HS256 JWT auth, DB-backed RBAC, user lifecycle, `bootstrap-admin`, transactional `AuditService` + sanitizer | `f2661bf` | — | `IMPLEMENTED` / `TESTED` |
| **M3** | Migration `0004` (`refurb_parts` removal & `vehicle_registration_history` immutability) + Vehicle, Registration, Vendor & Part APIs | `8a606a6`, `d7f655f` | `0004` | `IMPLEMENTED` / `TESTED` |
| **M4 — Migration `0005`** | Append-only `service_events` & `claim_evidence`, claim status state machine, refurb-claim validation, attribution vehicle lock | `6effe40` | `0005` | `ACCEPTED — M4 MIGRATION 0005` |
| **M4 Phase A** | Refurbishment records & installed/removed part APIs + `correct_refurb_*` integration | — | — | `PLANNED` (`NOT IMPLEMENTED`) |
| **M4 Phase B** | Warranty claims, service events, evidence & cross-version lineage APIs | — | — | `PLANNED` (`NOT IMPLEMENTED`) |
| **M5** | Deterministic part-attribution engine (`claim_attribution_assessments`, `claim_part_links`) | — | — | `PLANNED` (`NOT IMPLEMENTED`) |
| **M6** | Financial exposure & `cost_entries` composite FK / mutability hardening | — | Future M6 migration | `PLANNED` (`NOT IMPLEMENTED`) |
| **M7** | Repeat-failure clustering & immutable snapshots | — | — | `PLANNED` (`NOT IMPLEMENTED`) |
| **M8** | Preventive QC rule drafting & human review workflows | — | — | `PLANNED` (`NOT IMPLEMENTED`) |

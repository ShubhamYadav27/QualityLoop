# Product Roadmap

## Verified Milestone Status

| Milestone | Scope | Primary Dependencies | Status |
| --- | --- | --- | --- |
| **M1** | PostgreSQL 16 foundation, 21 tables, role split, `0001`–`0003` invariants, health endpoints | Docker + Postgres 16 | `IMPLEMENTED` (`5a371d4`) |
| **M2** | Argon2id + HS256 JWT, DB-backed RBAC, user lifecycle, `bootstrap-admin` CLI, transactional `AuditService` | M1 | `IMPLEMENTED` (`f2661bf`) |
| **M3** | Migration `0004` (`refurb_parts` & `vehicle_registration_history` hardening) + Vehicle, Registration, Vendor & Part APIs | M1, M2 | `IMPLEMENTED` (`8a606a6`, `d7f655f`) |
| **M4 — Migration `0005`** | Append-only `service_events` & `claim_evidence`, claim status state machine, refurb-claim consistency, lineage checks | M1–M3 | `ACCEPTED — M4 MIGRATION 0005` (`6effe40`) |
| **M4 Phase A** | Refurbishment Jobs (`refurb_records`) & Installed/Removed Parts (`refurb_parts`) APIs + `correct_refurb_*` integration | M3 master data, M4 Migration `0005` | `PLANNED` (`NOT IMPLEMENTED`) |
| **M4 Phase B** | Warranty Claims (`source_event_id` idempotency, `correct_warranty_claim`), `service_events`, `claim_evidence`, and vehicle traceability reads | M4 Phase A, Migration `0005` | `PLANNED` (`NOT IMPLEMENTED`) |
| **M5** | Deterministic part-attribution engine (`claim_attribution_assessments`, `claim_part_links`), vehicle `FOR SHARE` cutoff locks | M4 Phase A & B | `PLANNED` (`NOT IMPLEMENTED`) |
| **M6** | Financial exposure aggregation (`cost_entries` composite FK + append-only/mutability hardening, strict `NULL` vs `0.00` INR semantics) | M4 Phase B | `PLANNED` (`NOT IMPLEMENTED`) |
| **M7** | Repeat-failure clustering runs (`failure_patterns`, `pattern_detection_runs`, `failure_pattern_snapshots`, `pattern_evidence`) deduplicated by `logical_claim_id` | M4, M5 | `PLANNED` (`NOT IMPLEMENTED`) |
| **M8** | Preventive QC rule authoring & human review workflows wrapping `qc_internal.qc_*` procedures | M2, M5/M7 | `PLANNED` (`NOT IMPLEMENTED`) |

## Future Milestone Boundaries

- **M4 Phase A & B**: Must reuse the existing `21`-table schema, `lock_and_verify_write_actor`, `AuditService.record_event`, and `pg_errors` SQLSTATE decoders; must aggregate claim children across `logical_claim_id` and lock current `warranty_claims` rows before child writes.
- **M5–M8**: Must preserve non-causation guarantees, NULL-safe INR `NUMERIC(12, 2)` arithmetic (`known_total_cost = null` when zero `KNOWN` rows exist), and human approval gates (`QC_REVIEWER`/`ADMIN`) without adding microservices or async brokers.
- No delivery dates or performance benchmarks are claimed or projected.

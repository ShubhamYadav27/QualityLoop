# Database Invariants & Enforcement Boundaries

| Invariant | Enforcement Classification | Mechanism |
| --- | --- | --- |
| Exact `21` application tables + `alembic_version` | `DATABASE-ENFORCED` / `TESTED` | Migrations `0001`–`0005`; `vutto_app` lacks `CREATE` on `public` & `qc_internal` |
| Unique active registration plate across all vehicles | `DATABASE-ENFORCED` / `TESTED` | `ix_veh_reg_hist_unique_active_plate`, `ix_vehicles_curr_reg_normalized_unique` |
| Closed registration history immutability | `DATABASE-ENFORCED` / `TESTED` | `trg_vehicle_registration_history_guard_update` (`42501` even for `vutto_migrator`) |
| `vutto_app` cannot insert pre-closed registration rows | `DATABASE-ENFORCED` / `TESTED` | `trg_vehicle_registration_history_guard_insert` (`0004`) |
| Vehicle `vehicles.current_registration_*` cache parity with history | `APPLICATION-ENFORCED` / `TESTED` | Atomic single-transaction flush inside `VehicleService.assign_or_replace_registration` |
| Unique active serialized part installation `(part_id, serial_no)` | `DATABASE-ENFORCED` | `ix_refurb_parts_active_serial_unique` (`WHERE serial_no IS NOT NULL AND removed_at IS NULL AND is_current = true`) |
| `refurb_parts.removed_at` ↔ non-blank `removal_reason` consistency | `DATABASE-ENFORCED` / `TESTED` | `ck_refurb_parts_removal_consistency` + `correct_refurb_part` (`0004`) |
| Append-only `service_events` & `claim_evidence` + `[A-Z0-9_]+` codes | `DATABASE-ENFORCED` / `TESTED` | `0005` triggers + `REVOKE UPDATE` + CHECK constraints |
| Claim `v1` starts `OPEN`, transitions `OPEN → UNDER_REVIEW → CLOSED`, `CLOSED` terminal | `DATABASE-ENFORCED` / `TESTED` | `fn_guard_versioned_source_insert()` & `correct_warranty_claim()` (`0005`) |
| Refurbishment link on claim must be current and same-vehicle | `DATABASE-ENFORCED` / `TESTED` | `fn_guard_versioned_source_insert()` (`vehicles FOR KEY SHARE`) & `correct_warranty_claim()` (`0005`) |
| No claim vehicle reassignment after assessment on any version | `DATABASE-ENFORCED` / `TESTED` | `correct_warranty_claim()` queries `logical_claim_id` across `claim_attribution_assessments` (`0005`) |
| Historical `source_event_id` uniqueness + immutable `payload_hash` | `DATABASE-ENFORCED` / `TESTED` | SipHash `pg_advisory_xact_lock` + `fn_guard_versioned_source_insert()` (`0002`–`0003`) |
| Assessment source cutoff monotonicity (`v1.created_at > MAX(source_cutoff_at)`) | `DATABASE-ENFORCED` / `TESTED` | Unconditional DB assignment on `refurb_records` & `refurb_parts` (`0003`) |
| New `service_events`/`claim_evidence` must target `warranty_claims.is_current = true` | `PLANNED` (`APPLICATION-ENFORCED` in M4 Phase B) | Not yet guarded by DB trigger on child tables; future M4 services must lock claim row & verify `is_current = true` |
| `cost_entries` immutability & `(service_event_id, warranty_claim_id)` composite FK | `PLANNED` (Deferred to M6) | Intentionally excluded from Migration `0005` |
| Attribution completeness & non-HIGH category/batch/unknown policies | `DATABASE-ENFORCED` / `TESTED` | Deferred commit verifier + 10 NULL-safe CHECK constraints on `claim_part_links` (`0001`–`0002`) |

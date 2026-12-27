# Table Catalog (All 21 Application Tables)

Verified directly against live PostgreSQL 16.16 (`vutto_qualityloop`, `0005_m4_traceability_hardening`) and [app/models/](../../app/models/).

---

## 1. Identity & Audit

### `public.users`
- **Purpose**: Application user principals with Argon2id hashes and RBAC roles.
- **PK**: `pk_users (id uuid)`
- **Columns**: `id`, `username (varchar(64))`, `email (varchar(255))`, `password_hash (varchar(255))`, `role (varchar(24))`, `is_active (boolean)`, `created_at (timestamptz)`
- **Unique**: `uq_users_username`, `uq_users_email`
- **Checks**: `ck_users_role_valid`: `role IN ('ADMIN', 'ANALYST', 'QC_REVIEWER', 'READ_ONLY')`
- **Mutability / Grants**: Mutable lifecycle (`role`, `is_active`); `vutto_app` has `SELECT, INSERT, UPDATE` (`arw`). `0` triggers.
- **API Coverage**: `IMPLEMENTED` (`/api/v1/auth/*`, `/api/v1/users*`).

### `public.audit_logs`
- **Purpose**: Immutable append-only business, lifecycle, and security audit trail.
- **PK**: `pk_audit_logs (id uuid)`
- **Columns**: `id`, `actor_user_id (uuid NULL)`, `actor_role (varchar(32))`, `action (varchar(64))`, `entity_type (varchar(64))`, `entity_id (uuid)`, `reason (text NULL)`, `before_state (jsonb NULL)`, `after_state (jsonb NULL)`, `created_at (timestamptz)`
- **FK**: `fk_audit_logs_actor_user_id` → `users(id) RESTRICT`
- **Indexes**: `ix_audit_logs_entity_created (entity_type, entity_id, created_at)`, `ix_audit_logs_actor_created (actor_user_id, created_at)`
- **Mutability / Grants**: Append-only (`trg_audit_logs_immutable`, `trg_audit_logs_no_truncate`); `vutto_app` has `SELECT, INSERT` (`ar`).
- **API Coverage**: `IMPLEMENTED` (`GET /api/v1/audit-logs`).

---

## 2. Master Vehicle, Registration, Vendor & Part Catalog

### `public.vehicles`
- **Purpose**: Canonical vehicle identity (`UUID` immutable) and normalized active-registration cache.
- **PK**: `pk_vehicles (id uuid)`
- **Columns**: `id`, `vehicle_code (varchar(40))`, `vin_or_chassis_no (varchar(64) NULL)`, `vin_or_chassis_normalized (varchar(64) NULL)`, `current_registration_no (varchar(32) NULL)`, `current_registration_normalized (varchar(32) NULL)`, `make (varchar(64) NULL)`, `model (varchar(64) NULL)`, `model_year (integer NULL)`, `created_at (timestamptz)`
- **Unique / Partial Unique**: `uq_vehicles_vehicle_code`, `ix_vehicles_vin_normalized_unique (WHERE vin_or_chassis_normalized IS NOT NULL)`, `ix_vehicles_curr_reg_normalized_unique (WHERE current_registration_normalized IS NOT NULL)`
- **Checks**: `ck_vehicles_model_year`: `model_year IS NULL OR model_year >= 1980`
- **Mutability / Grants**: `vutto_app` has `SELECT, INSERT, UPDATE` (`arw`). `0` triggers.
- **API Coverage**: `IMPLEMENTED` (`/api/v1/vehicles*`).

### `public.vehicle_registration_history`
- **Purpose**: Active and historical license plate assignments per vehicle.
- **PK**: `pk_vehicle_registration_history (id uuid)`
- **Columns**: `id`, `vehicle_id (uuid)`, `registration_no (varchar(32))`, `registration_no_normalized (varchar(32))`, `is_current (boolean)`, `effective_from (timestamptz)`, `effective_to (timestamptz NULL)`, `change_reason (text NULL)`, `recorded_by (uuid NULL)`, `recorded_at (timestamptz)`
- **FKs**: `fk_veh_reg_hist_vehicle_id` → `vehicles(id) RESTRICT`, `fk_veh_reg_hist_recorded_by` → `users(id) RESTRICT`
- **Checks**: `ck_veh_reg_hist_effective_window`: `(is_current=true AND effective_to IS NULL) OR (is_current=false AND effective_to IS NOT NULL AND effective_to >= effective_from)`
- **Indexes**: `ix_veh_reg_hist_one_current_per_vehicle (UNIQUE vehicle_id WHERE is_current=true)`, `ix_veh_reg_hist_unique_active_plate (UNIQUE registration_no_normalized WHERE is_current=true)`, `ix_veh_reg_hist_plate_lookup (registration_no_normalized, effective_from)`
- **Triggers (`0004`)**: `trg_vehicle_registration_history_guard_insert` (blocks non-`vutto_migrator` closed-row inserts), `trg_vehicle_registration_history_guard_update` (allows only active→closed transitions, freezes immutable columns).
- **API Coverage**: `IMPLEMENTED` (`/api/v1/vehicles/{vehicle_id}/registrations`).

### `public.vendors`
- **Purpose**: Part supplier master catalog.
- **PK**: `pk_vendors (id uuid)`
- **Columns**: `id`, `vendor_code (varchar(40))`, `name (varchar(200))`, `status (varchar(24))`, `created_at (timestamptz)`
- **Unique / Checks**: `uq_vendors_vendor_code`, `ck_vendors_status` (`status IN ('ACTIVE', 'INACTIVE')`)
- **Mutability / Grants**: `vutto_app` has `SELECT, INSERT, UPDATE` (`arw`). `0` triggers.
- **API Coverage**: `IMPLEMENTED` (`/api/v1/vendors*`).

### `public.parts`
- **Purpose**: Canonical part SKU catalog with optional JSONB vehicle compatibility list.
- **PK**: `pk_parts (id uuid)`
- **Columns**: `id`, `part_sku (varchar(64))`, `name (varchar(200))`, `part_category (varchar(64))`, `compatible_makes_models (jsonb NULL)`, `created_at (timestamptz)`
- **Unique / Index**: `uq_parts_part_sku`, `ix_parts_part_category`
- **Mutability / Grants**: `vutto_app` has `SELECT, INSERT, UPDATE` (`arw`). `0` triggers.
- **API Coverage**: `IMPLEMENTED` (`/api/v1/parts*`).

---

## 3. Versioned Refurbishment Sources

### `public.refurb_records`
- **Purpose**: Versioned vehicle refurbishment job header.
- **PK**: `pk_refurb_records (id uuid)`
- **Columns**: `id`, `logical_refurb_id (uuid)`, `record_version (integer)`, `is_current (boolean)`, `superseded_by_id (uuid NULL)`, `correction_reason (text NULL)`, `refurb_code (varchar(40))`, `vehicle_id (uuid)`, `started_at (timestamptz)`, `completed_at (timestamptz NULL)`, `facility_code (varchar(40))`, `status (varchar(24))`, `created_at (timestamptz, default clock_timestamp())`, `superseded_at (timestamptz NULL)`
- **FKs**: `fk_refurb_records_vehicle_id` → `vehicles(id)`, deferrable `fk_refurb_records_superseded_by_same_logical (superseded_by_id, logical_refurb_id)`
- **Uniques / Partial Uniques**: `uq_refurb_records_id_logical`, `uq_refurb_records_logical_version`, `uq_refurb_records_superseded_by_id`, `ix_refurb_records_one_current_per_logical (WHERE is_current=true)`, `ix_refurb_records_current_code_unique (WHERE is_current=true)`
- **Checks**: `ck_refurb_records_status` (`IN_PROGRESS`, `COMPLETED`, `CANCELLED`), `ck_refurb_records_completed_after_started`, `ck_refurb_records_version_pos`, `ck_refurb_records_no_self_supersede`, `ck_refurb_records_current_superseded_pair`, `ck_refurb_records_correction_reason`
- **Triggers (`4`)**: insert guard, DML guard, no-truncate, deferred chain verifier. `vutto_app`: `ar`.
- **API Coverage**: `NOT IMPLEMENTED` (`PLANNED` M4 Phase A).

### `public.refurb_parts`
- **Purpose**: Versioned vehicle part installation and removal lifecycle tied to `refurb_records`.
- **PK**: `pk_refurb_parts (id uuid)`
- **Columns**: `id`, `logical_part_install_id (uuid)`, `record_version (integer)`, `is_current (boolean)`, `superseded_by_id (uuid NULL)`, `correction_reason (text NULL)`, `refurb_record_id (uuid)`, `part_id (uuid)`, `vendor_id (uuid NULL)`, `part_category (varchar(64))`, `serial_no (varchar(100) NULL)`, `batch_no (varchar(100) NULL)`, `installed_at (timestamptz)`, `removed_at (timestamptz NULL)`, `removal_reason (text NULL)`, `created_at (timestamptz, default clock_timestamp())`, `superseded_at (timestamptz NULL)`
- **FKs**: `fk_refurb_parts_refurb_record_id`, `fk_refurb_parts_part_id`, `fk_refurb_parts_vendor_id`, deferrable `fk_refurb_parts_superseded_by_same_logical`
- **Uniques / Partial Uniques**: `uq_refurb_parts_id_logical`, `uq_refurb_parts_logical_version`, `uq_refurb_parts_superseded_by_id`, `ix_refurb_parts_one_current_per_logical`, **`ix_refurb_parts_active_serial_unique (part_id, serial_no WHERE serial_no IS NOT NULL AND removed_at IS NULL AND is_current = true)`**
- **Checks**: `ck_refurb_parts_removed_after_installed`, `ck_refurb_parts_removal_consistency` (`0004`: `removed_at IS NULL <-> removal_reason IS NULL` and non-blank reason when set), `ck_refurb_parts_serial_norm`, `ck_refurb_parts_batch_norm`, version/supersession/reason checks
- **Triggers (`5`)**: insert guard, DML guard, no-truncate, deferred chain verifier, `trg_refurb_parts_post_assessment_audit` (`SECURITY DEFINER`). `vutto_app`: `ar`.
- **API Coverage**: `NOT IMPLEMENTED` (`PLANNED` M4 Phase A).

---

## 4. Warranty Claims, Service Events & Evidence

### `public.warranty_claims`
- **Purpose**: Versioned post-sale warranty claim with intake idempotency (`source_event_id`, `payload_hash`) and `0005` lifecycle enforcement (`OPEN → UNDER_REVIEW → CLOSED`).
- **PK**: `pk_warranty_claims (id uuid)`
- **Columns**: `id`, `logical_claim_id (uuid)`, `record_version (integer)`, `is_current (boolean)`, `superseded_by_id (uuid NULL)`, `correction_reason (text NULL)`, `claim_code (varchar(40))`, `source_event_id (varchar(128))`, `payload_hash (varchar(64))`, `vehicle_id (uuid)`, `refurb_record_id (uuid NULL)`, `failure_occurred_at (timestamptz)`, `reported_at (timestamptz)`, `failure_category (varchar(64))`, `symptom_summary (text)`, `status (varchar(24))`, `created_at (timestamptz, default clock_timestamp())`, `superseded_at (timestamptz NULL)`
- **FKs**: `fk_warranty_claims_vehicle_id`, `fk_warranty_claims_refurb_record_id`, deferrable `fk_warranty_claims_superseded_by_same_logical`
- **Uniques / Partial Uniques**: `uq_warranty_claims_id_logical`, `uq_warranty_claims_logical_version`, `uq_warranty_claims_superseded_by_id`, `ix_warranty_claims_one_current_per_logical`, `ix_warranty_claims_current_source_event_unique` *(plus historical cross-version enforcement inside `fn_guard_versioned_source_insert`)*, `ix_warranty_claims_current_claim_code_unique`
- **Checks**: `ck_warranty_claims_status` (`OPEN`, `UNDER_REVIEW`, `CLOSED`), `ck_warranty_claims_reported_after_failure`, `ck_warranty_claims_source_event_no_ws`, version/supersession/reason checks
- **Triggers (`4`)**: insert guard (`0005` enforces v1 `OPEN` + `refurb_record_id` vehicle/currentness), DML guard, no-truncate, deferred chain verifier. `vutto_app`: `ar`.
- **API Coverage**: `NOT IMPLEMENTED` (`PLANNED` M4 Phase B).

### `public.service_events`
- **Purpose**: Append-only inspection/diagnostic/repair event log linked to a warranty claim version (`0005` hardened).
- **PK**: `pk_service_events (id uuid)`
- **Columns**: `id`, `warranty_claim_id (uuid)`, `event_code (varchar(40))`, `event_type (varchar(40))`, `occurred_at (timestamptz)`, `odometer_km (integer NULL)`, `notes (text)`, `created_at (timestamptz)`
- **FK**: `fk_service_events_warranty_claim_id` → `warranty_claims(id) RESTRICT`
- **Uniques / Indexes**: `uq_service_events_event_code`, `uq_service_events_id_claim (id, warranty_claim_id)`, `ix_service_events_claim_occurred`
- **Checks**: `ck_service_events_odometer_nonneg`, `ck_service_events_event_type_norm` (`0005`: `^[A-Z0-9_]+$` and no spaces/control chars)
- **Triggers (`2`, `0005`)**: `trg_service_events_immutable`, `trg_service_events_no_truncate`. `vutto_app`: `ar`.
- **API Coverage**: `NOT IMPLEMENTED` (`PLANNED` M4 Phase B).

### `public.claim_evidence`
- **Purpose**: Append-only diagnostic evidence item attached to a claim and optional same-claim service event (`0005` hardened).
- **PK**: `pk_claim_evidence (id uuid)`
- **Columns**: `id`, `warranty_claim_id (uuid)`, `service_event_id (uuid NULL)`, `evidence_type (varchar(40))`, `target_part_category (varchar(64) NULL)`, `target_part_sku (varchar(64) NULL)`, `target_serial_no (varchar(100) NULL)`, `target_batch_no (varchar(100) NULL)`, `summary (text)`, `observed_at (timestamptz)`, `metadata_json (jsonb)`
- **FKs**: `fk_claim_evidence_claim`, composite `fk_claim_evidence_service_event_claim (service_event_id, warranty_claim_id)` → `service_events(id, warranty_claim_id)`
- **Checks**: `ck_claim_evidence_serial_norm`, `ck_claim_evidence_batch_norm`, `ck_claim_evidence_sku_norm`, `ck_claim_evidence_evidence_type_norm` (`0005`), `ck_claim_evidence_part_category_norm` (`0005`, NULL-preserving)
- **Indexes**: `ix_claim_evidence_claim_type`, partial `ix_claim_evidence_target_serial_no`, partial `ix_claim_evidence_target_batch_no`
- **Triggers (`2`, `0005`)**: `trg_claim_evidence_immutable`, `trg_claim_evidence_no_truncate`. `vutto_app`: `ar`.
- **API Coverage**: `NOT IMPLEMENTED` (`PLANNED` M4 Phase B).

---

## 5. Attribution, Finance, Pattern Intelligence & QC (M5–M8 `NOT IMPLEMENTED` APIs)

### `public.claim_attribution_assessments`
- **PK**: `pk_claim_attribution_assessments (id)` | **Grants**: `ar` | **Triggers**: `4` (insert guard/cutoff stamp, deferred completeness verifier, immutable, no-truncate)
- **Columns**: `id`, `warranty_claim_id`, `overall_status`, `candidate_evaluation_complete`, `evaluated_parts_count`, `eligible_candidates_count`, `competing_candidates_count`, `requires_human_review`, `evidence_summary`, `causal_disclaimer`, `evaluated_by (NULL)`, `evaluated_at (default clock_timestamp())`, `source_cutoff_at (default clock_timestamp())`
- **Checks**: `overall_status IN ('ATTRIBUTED_HIGH', 'ATTRIBUTED_NEEDS_REVIEW', 'AMBIGUOUS', 'NO_MATCH', 'INSUFFICIENT_EVIDENCE')`, non-negative counts, `ck_assessments_high_prereq`.

### `public.claim_part_links`
- **PK**: `pk_claim_part_links (id)` | **Grants**: `ar` | **Triggers**: `3` (immutable, no-truncate, deferred commit verifier)
- **Columns**: `id`, `assessment_id`, `warranty_claim_id`, `refurb_part_id`, `attribution_status`, `confidence_level (NULL)`, `evidence_strength`, `compatibility_status`, `is_competing_candidate`, `vendor_identified`, `requires_human_review`, `matching_criteria (jsonb)`, `explanation`
- **Checks**: 10 NULL-safe policy CHECK constraints enforcing candidate/confidence/evidence/compatibility/review invariants (`0001`).

### `public.cost_entries`
- **PK**: `pk_cost_entries (id)` | **Grants**: `arw` *(M6 hardening deferred)* | **Triggers**: `0`
- **Columns**: `id`, `warranty_claim_id`, `service_event_id (NULL)`, `cost_type (varchar(40))`, `cost_status (varchar(24))`, `amount_inr (numeric(12,2) NULL)`, `currency (varchar(3))`, `recorded_at`, `notes (NULL)`
- **Checks**: `currency = 'INR'`, `cost_status IN ('KNOWN', 'MISSING', 'PENDING_ASSESSMENT')`, `ck_cost_entries_status_amount` (`KNOWN` requires `amount_inr >= 0`; `MISSING`/`PENDING_ASSESSMENT` requires `amount_inr IS NULL`).

### `public.failure_patterns`
- **PK**: `pk_failure_patterns (id)` | **Grants**: `arw` | **Triggers**: `0`
- **Columns**: `id`, `pattern_code (uq)`, `pattern_key (uq)`, `failure_category`, `part_category`, `vehicle_make (NULL)`, `vehicle_model (NULL)`, `grouping_criteria (jsonb)`, `created_at`

### `public.pattern_detection_runs`
- **PK**: `pk_pattern_detection_runs (id)` | **Grants**: `ar` | **Triggers**: `2` (append-only + no-truncate)
- **Columns**: `id`, `run_code (uq)`, `window_start`, `window_end (>= window_start)`, `min_distinct_vehicles (>= 1)`, `min_total_claims (>= 1)`, `grouping_strategy`, `executed_by (FK users.id NULL)`, `executed_at`

### `public.failure_pattern_snapshots`
- **PK**: `pk_failure_pattern_snapshots (id)` | **Grants**: `ar` | **Triggers**: `2` (append-only + no-truncate)
- **Columns**: `id`, `detection_run_id`, `failure_pattern_id`, `distinct_vehicle_count`, `total_claim_count (>= distinct_vehicle_count)`, `sample_status ('INSUFFICIENT_SAMPLE'|'RECURRING_PATTERN_OBSERVED')`, `window_start`, `window_end`, `detected_at`; Unique `(detection_run_id, failure_pattern_id)`

### `public.pattern_evidence`
- **PK**: `pk_pattern_evidence (id)` | **Grants**: `ar` | **Triggers**: `2` (append-only + no-truncate)
- **Columns**: `id`, `pattern_snapshot_id`, `warranty_claim_id`, `claim_part_link_id (NULL)`, `snapshot_note`; Composite FK `(claim_part_link_id, warranty_claim_id)`; Split partial unique indexes for `NULL` vs `NOT NULL` `claim_part_link_id`

### `public.qc_prevention_rules`
- **PK**: `pk_qc_prevention_rules (id)` | **Grants**: `ar` | **Triggers**: `3` (`trg_qc_rules_initial_insert`, `trg_qc_prevention_rules_active_version`, `trg_qc_rules_no_truncate`)
- **Columns**: `id`, `rule_code (uq)`, `title`, `target_part_category`, `target_failure_category`, `current_active_version_id (NULL)`, `created_by`, `created_at`; Composite FK `(current_active_version_id, id)` → `qc_rule_versions(id, rule_id)`

### `public.qc_rule_versions`
- **PK**: `pk_qc_rule_versions (id)` | **Grants**: `ar` | **Triggers**: `3` (`trg_qc_versions_initial_insert`, `trg_qc_rule_versions_guard`, `trg_qc_versions_no_truncate`)
- **Columns**: `id`, `rule_id`, `version_number (>= 1)`, `status ('PENDING_REVIEW'|'APPROVED'|'REJECTED'|'RETIRED')`, `check_instruction`, `evidence_snapshot (jsonb)`, `effective_from (NULL)`, `effective_to (NULL)`, `created_by`, `created_at`

### `public.qc_rule_approvals`
- **PK**: `pk_qc_rule_approvals (id)` | **Grants**: `r` (`SELECT` only for `vutto_app`) | **Triggers**: `2` (immutable + no-truncate)
- **Columns**: `id`, `rule_version_id`, `reviewer_id`, `decision ('APPROVED'|'REJECTED'|'RETIRED')`, `decision_reason`, `decided_at`

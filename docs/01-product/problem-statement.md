# Problem Statement & Domain Separation

## A. Implemented vs. Planned vs. Product Hypotheses

| Category | Item | Classification |
| --- | --- | --- |
| **A. Implemented Functionality** | JWT/Argon2id auth, DB-backed RBAC, user management, transactional `AuditService`, Vehicles, Registration History, Vendors, Parts APIs, plus 21-table hardened PostgreSQL foundation (`0001`–`0005`) | `IMPLEMENTED` / `TESTED` |
| **B. Planned Functionality** | Refurbishment & Installed-Part APIs (`M4 Phase A`), Warranty Claims & Evidence APIs (`M4 Phase B`), Attribution engine (`M5`), INR Financial Exposure (`M6`), Repeat-Failure Runs (`M7`), Preventive QC workflow (`M8`) | `PLANNED` (`NOT IMPLEMENTED`) |
| **C. Product Hypotheses Requiring Customer Validation** | Whether refurbished two-wheeler / vehicle workshops consistently capture serial/batch identifiers at installation; whether connecting post-sale claims to refurbishment batches measurably reduces repeat failures; what minimum sample thresholds constitute actionable recurrence | `UNVERIFIED` (Portfolio Hypothesis) |

> **Honesty Boundary**: Vutto QualityLoop does not claim that Vutto officially commissioned, validated, or operates this system, nor does it assert any internal operational gap at Vutto. All repository test data is synthetic.

---

## B. Core Domain Principles

### 1. Why Vehicle-Level & Part-Level Traceability Matter
- License plates can change over a vehicle's lifetime, whereas `vehicles.id` (UUID) is immutable (`vehicle_registration_history` tracks `effective_from`/`effective_to`).
- Linking a warranty claim only to a `vehicle_id` or a refurbishment work order (`refurb_records.id`) is insufficient when multiple parts were installed or removed at different times across multiple refurbishment visits. Versioned `refurb_parts` tracks `installed_at`, `removed_at`, `removal_reason`, `vendor_id`, `serial_no`, and `batch_no` per logical installation (`logical_part_install_id`).

### 2. Evidence vs. Attribution
- **Evidence (`claim_evidence`)** records raw diagnostic or technician observations (`evidence_type`, `target_part_category`, `target_part_sku`, `target_serial_no`, `target_batch_no`, `summary`). It does **not** hold a foreign key to `refurb_parts.id`.
- **Attribution (`claim_attribution_assessments` + `claim_part_links`)** is a separate, replay-reproducible evaluation snapshot performed at a database-assigned `source_cutoff_at` timestamp, classifying each vehicle refurbishment part into `CANDIDATE`, `AMBIGUOUS`, `EXCLUDED_TEMPORAL`, `NO_MATCH`, or `INSUFFICIENT_EVIDENCE` with an explicit `causal_disclaimer`.

### 3. Correlation vs. Causation
- Even `HIGH` confidence in the attribution schema (`ck_claim_part_links_high_requirements`) strictly requires temporal eligibility, `SERIAL_EXACT` or `PART_SKU_EXACT` evidence, `MATCHED` vehicle compatibility, zero competing candidates (`is_competing_candidate = false`), and `requires_human_review = false`—yet still carries an explicit non-causation `causal_disclaimer`.
- Category-only (`CATEGORY_EVIDENCE`) and batch-only (`BATCH_EXACT`) evidence are database-constrained (`ck_claim_part_links_category_batch_always_review`) so they can **never** achieve `HIGH` confidence and **always** require human review (`requires_human_review = true`).

### 4. Why Historical Records Must Remain Traceable
- If refurbishment records or warranty claims are later corrected, silently overwriting historical rows would invalidate committed attribution assessments and financial summaries.
- Instead, `refurb_records`, `refurb_parts`, and `warranty_claims` use immutable row versions (`record_version = 1, 2, ...`, `superseded_at`) while `claim_attribution_assessments.source_cutoff_at` and `fn_get_assessment_source_parts(uuid)` allow deterministic replay of the exact part set visible when an assessment ran.

### 5. Repeat-Failure Intelligence & Preventive QC Vision
- Once M4–M7 are built, `pattern_detection_runs` will cluster claims across distinct vehicles (`total_claim_count >= distinct_vehicle_count`) deduplicating by `logical_claim_id` and separating `INSUFFICIENT_SAMPLE` from `RECURRING_PATTERN_OBSERVED`.
- Preventive QC checks (`qc_prevention_rules` / `qc_rule_versions`) will still require explicit human `APPROVED` decisions stored in append-only `qc_rule_approvals` via `qc_internal` before activation (`M8`).

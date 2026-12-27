# Data Model (21 Application Tables)

All 21 tables are registered centrally in [app/db/models_registry.py](../../app/db/models_registry.py) and verified against the live PostgreSQL 16.16 catalog (`207` total columns across `21` tables).

## Entity-Relationship Overview

```mermaid
erDiagram
    users ||--o{ audit_logs : "actor_user_id"
    users ||--o{ vehicle_registration_history : "recorded_by"
    users ||--o{ claim_attribution_assessments : "evaluated_by"
    users ||--o{ pattern_detection_runs : "executed_by"
    users ||--o{ qc_prevention_rules : "created_by"
    users ||--o{ qc_rule_versions : "created_by"
    users ||--o{ qc_rule_approvals : "reviewer_id"

    vehicles ||--o{ vehicle_registration_history : "vehicle_id"
    vehicles ||--o{ refurb_records : "vehicle_id"
    vehicles ||--o{ warranty_claims : "vehicle_id"

    refurb_records ||--o{ refurb_parts : "refurb_record_id"
    refurb_records ||--o{ warranty_claims : "refurb_record_id (nullable)"
    parts ||--o{ refurb_parts : "part_id"
    vendors ||--o{ refurb_parts : "vendor_id (nullable)"

    warranty_claims ||--o{ service_events : "warranty_claim_id"
    warranty_claims ||--o{ claim_evidence : "warranty_claim_id"
    service_events ||--o{ claim_evidence : "(service_event_id, warranty_claim_id)"
    warranty_claims ||--o{ cost_entries : "warranty_claim_id"
    service_events ||--o{ cost_entries : "service_event_id (nullable)"

    warranty_claims ||--o{ claim_attribution_assessments : "warranty_claim_id"
    claim_attribution_assessments ||--o{ claim_part_links : "(assessment_id, warranty_claim_id)"
    refurb_parts ||--o{ claim_part_links : "refurb_part_id"

    pattern_detection_runs ||--o{ failure_pattern_snapshots : "detection_run_id"
    failure_patterns ||--o{ failure_pattern_snapshots : "failure_pattern_id"
    failure_pattern_snapshots ||--o{ pattern_evidence : "pattern_snapshot_id"
    warranty_claims ||--o{ pattern_evidence : "warranty_claim_id"
    claim_part_links ||--o{ pattern_evidence : "(claim_part_link_id, warranty_claim_id)"

    qc_prevention_rules ||--o{ qc_rule_versions : "rule_id"
    qc_rule_versions ||--o{ qc_prevention_rules : "current_active_version_id"
    qc_rule_versions ||--o{ qc_rule_approvals : "rule_version_id"
```

## Domain Clusters & Current API Coverage

| Domain Cluster | Tables (`21` Total) | API Status |
| --- | --- | --- |
| **Identity & Audit** | `users`, `audit_logs` | `IMPLEMENTED` (M2) |
| **Vehicle & Catalog** | `vehicles`, `vehicle_registration_history`, `vendors`, `parts` | `IMPLEMENTED` (M3) |
| **Refurbishment** | `refurb_records`, `refurb_parts` | `DATABASE-ENFORCED`; API `PLANNED` (M4 Phase A) |
| **Warranty & Evidence** | `warranty_claims`, `service_events`, `claim_evidence` | `DATABASE-ENFORCED` (`0005`); API `PLANNED` (M4 Phase B) |
| **Attribution** | `claim_attribution_assessments`, `claim_part_links` | `DATABASE-ENFORCED` (`0001`–`0002`); API `PLANNED` (M5) |
| **Financial Exposure** | `cost_entries` | Partial DB schema (`0001`); M6 hardening & API `PLANNED` |
| **Repeat Failure** | `failure_patterns`, `pattern_detection_runs`, `failure_pattern_snapshots`, `pattern_evidence` | `DATABASE-ENFORCED` (`0001`); API `PLANNED` (M7) |
| **Preventive QC** | `qc_prevention_rules`, `qc_rule_versions`, `qc_rule_approvals` | `DATABASE-ENFORCED` (`0001`–`0002`); API `PLANNED` (M8) |

For exact column definitions, constraints, and indexes, see [Table Catalog](../03-database/table-catalog.md).

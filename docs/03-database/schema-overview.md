# Schema Overview

The Vutto QualityLoop PostgreSQL 16.16 schema contains **21 application tables** in `public` (excluding `alembic_version`) plus the `qc_internal` schema (`DATABASE-ENFORCED`, migration head `0005_m4_traceability_hardening`).

## Table Classification by Mutability & `vutto_app` Grants

| Tier | Tables | `vutto_app` Grants (`relacl`) | Mutation Mechanism |
| --- | --- | --- | --- |
| **Mutable Master / Account Tables** | `users`, `vehicles`, `vendors`, `parts`, `failure_patterns`, `cost_entries` *(M6 hardening pending)* | `SELECT, INSERT, UPDATE` (`arw`) | Application ORM updates under transactional locks (`cost_entries` hardening & composite FK deferred to M6) |
| **Active-to-Closed Guarded History** | `vehicle_registration_history` | `SELECT, INSERT, UPDATE` (`arw`) | Direct `INSERT` must be active (`is_current=true, effective_to=NULL`); `UPDATE` permitted **only** for active→closed transition via trigger (`0004`) |
| **Versioned Source Tables** | `refurb_records`, `refurb_parts`, `warranty_claims` | `SELECT, INSERT` (`ar`) | Initial v1 `INSERT` allowed (`status='OPEN'` enforced for claims in `0005`); updates/corrections exclusively via `public.correct_*` `SECURITY DEFINER` |
| **QC Controlled Tables** | `qc_prevention_rules`, `qc_rule_versions` | `SELECT, INSERT` (`ar`) | Initial insert only (`PENDING_REVIEW`, `current_active_version_id=NULL`); transitions exclusively via `qc_internal.qc_*` `SECURITY DEFINER` |
| **Strictly Append-Only (`INSERT + SELECT`)** | `audit_logs`, `service_events`, `claim_evidence`, `claim_attribution_assessments`, `claim_part_links`, `pattern_detection_runs`, `failure_pattern_snapshots`, `pattern_evidence` | `SELECT, INSERT` (`ar`) | `BEFORE UPDATE OR DELETE` + `BEFORE TRUNCATE` triggers reject all updates/deletes/truncates (`42501`) |
| **Read-Only Approval Ledger** | `qc_rule_approvals` | `SELECT` (`r`) | Written exclusively inside `qc_internal` `SECURITY DEFINER` procedures |

## Schema Relationship Diagram

```mermaid
flowchart LR
    V["vehicles"] --> VRH["vehicle_registration_history"]
    V --> RR["refurb_records (versioned)"]
    RR --> RP["refurb_parts (versioned)"]
    P["parts"] --> RP
    VND["vendors"] --> RP
    V --> WC["warranty_claims (versioned)"]
    RR -.->|"optional current same-vehicle"| WC
    WC --> SE["service_events (append-only)"]
    WC --> CE["claim_evidence (append-only)"]
    SE -.-> CE
    WC --> COST["cost_entries (INR)"]
    SE -.-> COST
    WC --> CAA["claim_attribution_assessments (append-only)"]
    CAA --> CPL["claim_part_links (append-only)"]
    RP --> CPL
    PDR["pattern_detection_runs"] --> FPS["failure_pattern_snapshots"]
    FP["failure_patterns"] --> FPS
    FPS --> PE["pattern_evidence"]
    WC --> PE
    CPL -.-> PE
    QPR["qc_prevention_rules"] <--> QRV["qc_rule_versions"]
    QRV --> QRA["qc_rule_approvals (read-only app)"]
```

# Product Overview

**Vutto QualityLoop — Warranty-to-Refurbishment Failure Intelligence Engine** is an independent portfolio backend prototype built as a Python 3.12 / FastAPI / PostgreSQL 16 modular monolith.

## Purpose & Core Workflow

The system models an end-to-end traceability loop connecting vehicle refurbishment activity to post-sale warranty claims and human-reviewed preventive quality control:

1. **Master Identity & Catalog** (`IMPLEMENTED` in M3): Track canonical vehicles, historical and active registration plates, supplier vendors, and part SKUs with make/model compatibility metadata.
2. **Refurbishment Execution** (`PARTIALLY IMPLEMENTED`: DB schema & `SECURITY DEFINER` correction functions exist from M1/M3; APIs `PLANNED` in M4 Phase A): Record refurbishment work orders (`refurb_records`) and versioned part installations/removals (`refurb_parts`) with optional serial numbers, batch numbers, vendor provenance, and mandatory removal reasons.
3. **Warranty Claims, Service Events & Evidence** (`PARTIALLY IMPLEMENTED`: DB schema & Migration `0005` hardening exist; APIs `PLANNED` in M4 Phase B): Ingest idempotent warranty claims (`source_event_id` + `payload_hash`), manage status lifecycle (`OPEN → UNDER_REVIEW → CLOSED`), and record append-only service events and evidence observations (`target_part_category`, `target_part_sku`, `target_serial_no`, `target_batch_no`).
4. **Evidence-Based Attribution** (`PARTIALLY IMPLEMENTED` DB / `NOT IMPLEMENTED` App — `PLANNED` M5): Evaluate all vehicle refurbishment parts active at a claim's failure/cutoff window using explicit tri-state compatibility (`MATCHED`, `INCOMPATIBLE`, `UNKNOWN`), evidence strength hierarchy (`SERIAL_EXACT`, `PART_SKU_EXACT`, `BATCH_EXACT`, `CATEGORY_EVIDENCE`, `NONE`), competing-candidate checks, and mandatory human-review flags.
5. **Financial Cost Exposure** (`PARTIALLY IMPLEMENTED` DB / `NOT IMPLEMENTED` App — `PLANNED` M6): Record `INR` monetary entries (`NUMERIC(12, 2)`) distinguishing `KNOWN` amounts (`>= 0.00`) from explicit `MISSING` and `PENDING_ASSESSMENT` states (`NULL`).
6. **Repeat-Failure Intelligence** (`PARTIALLY IMPLEMENTED` DB / `NOT IMPLEMENTED` App — `PLANNED` M7): Cluster claims across vehicles via immutable detection runs, snapshots (`INSUFFICIENT_SAMPLE` vs `RECURRING_PATTERN_OBSERVED`), and claim-level evidence links without double-counting claim versions.
7. **Preventive QC Governance** (`PARTIALLY IMPLEMENTED` DB / `NOT IMPLEMENTED` App — `PLANNED` M8): Draft preventive QC rules, require human `QC_REVIEWER` or `ADMIN` approval via `qc_internal` `SECURITY DEFINER` workflows, activate one approved version at a time, and log immutable approvals.

## Intended User Roles

Supported directly by [app/core/roles.py](../../app/core/roles.py) and `users.ck_users_role_valid`:

- **`ADMIN`**: User provisioning and lifecycle management, master/source writes, audit reading, QC decisions (where permitted by `QC_DECISION_ROLES`).
- **`ANALYST`**: Vehicle, registration, vendor, and part writes; future refurbishment/warranty/attribution/pattern analysis (`SOURCE_CORRECTION_ROLES = {ADMIN, ANALYST}`); audit reading (`AUDIT_LOG_READ_ROLES`).
- **`QC_REVIEWER`**: Read access across master entities and audit logs; authorized role for future preventive QC approval decisions (`QC_DECISION_ROLES = {ADMIN, QC_REVIEWER}`).
- **`READ_ONLY`**: Authenticated read-only inspection of business entities; denied writes and denied `GET /api/v1/audit-logs`.

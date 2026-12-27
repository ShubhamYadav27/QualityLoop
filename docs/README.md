# Vutto QualityLoop — Engineering Documentation Index

**Baseline:** Branch `main` @ `6effe402319ae1ce66ef9393d9274dbe51173258` | **Migration Head:** `0005_m4_traceability_hardening` | **Schema:** 21 tables (`public`) + `qc_internal`

## Status Labels Used Across Docs

Every feature or invariant in this documentation set is explicitly labeled:

| Label | Meaning |
| --- | --- |
| `IMPLEMENTED` | Present in committed application code (`app/`), migrations, or CLI |
| `TESTED` | Verified by automated tests in `tests/` (reported M4 baseline: `60 passed, 0 failed, 0 skipped`) |
| `DATABASE-ENFORCED` | Enforced directly by PostgreSQL 16 constraints, triggers, indexes, ACLs, or `SECURITY DEFINER` routines |
| `APPLICATION-ENFORCED` | Enforced by FastAPI, Pydantic v2, or SQLAlchemy services (not independently guaranteed by PostgreSQL alone) |
| `PARTIALLY IMPLEMENTED` | Database table/invariants exist, while API/service layer is not yet implemented |
| `PLANNED` | Approved upcoming milestone scope (`M4 Phase A`, `M4 Phase B`, `M5`–`M8`) |
| `NOT IMPLEMENTED` | No implementation exists in `app/` |
| `UNVERIFIED` | Cannot be verified from repository or live catalog alone |

---

## Directory Map

### 01 — Product & Domain Context
- [Product Overview](01-product/product-overview.md)
- [Problem Statement & Product Hypotheses](01-product/problem-statement.md)
- [Scope & Non-Goals](01-product/scope-and-non-goals.md)
- [Terminology Glossary](01-product/terminology-glossary.md)
- [Product Roadmap](01-product/product-roadmap.md)

### 02 — System & Application Architecture
- [System Architecture](02-architecture/system-architecture.md)
- [Application Architecture](02-architecture/application-architecture.md)
- [Database Architecture](02-architecture/database-architecture.md)
- [Data Model](02-architecture/data-model.md)
- [Data Flow](02-architecture/data-flow.md)
- [Transaction & Concurrency](02-architecture/transaction-and-concurrency.md)
- [Versioning & Lineage](02-architecture/versioning-and-lineage.md)
- [Architecture Decisions Summary](02-architecture/architecture-decisions.md)

### 03 — Database Reference (PostgreSQL 16.16)
- [Schema Overview](03-database/schema-overview.md)
- [Table Catalog (All 21 Tables)](03-database/table-catalog.md)
- [Relationships & Constraints](03-database/relationships-and-constraints.md)
- [Migrations (0001–0005)](03-database/migrations.md)
- [Database Roles & Privileges](03-database/database-roles-and-privileges.md)
- [Triggers & Functions](03-database/triggers-and-functions.md)
- [Database Invariants](03-database/database-invariants.md)

### 04 — Security & Auditability
- [Authentication](04-security/authentication.md)
- [Authorization & RBAC](04-security/authorization-and-rbac.md)
- [Audit Logging](04-security/audit-logging.md)
- [Security Controls & Trust Boundaries](04-security/security-controls.md)
- [Threat Model](04-security/threat-model.md)

### 05 — REST API Reference (`/api/v1`)
- [API Overview & Implemented vs Planned Matrix](05-api/api-overview.md)
- [Health & Authentication Endpoints](05-api/authentication-endpoints.md)
- [User Management Endpoints](05-api/user-endpoints.md)
- [Audit Endpoints](05-api/audit-endpoints.md)
- [Vehicle & Registration Endpoints](05-api/vehicle-endpoints.md)
- [Vendor Endpoints](05-api/vendor-endpoints.md)
- [Part Catalog Endpoints](05-api/part-endpoints.md)
- [Error Handling & SQLSTATE Mapping](05-api/error-handling.md)
- [Pagination & Filtering](05-api/pagination-and-filtering.md)

### 06 — Engineering Standards & Testing
- [Coding Conventions](06-engineering/coding-conventions.md)
- [Testing Strategy](06-engineering/testing-strategy.md)
- [Test Environment & DB Isolation](06-engineering/test-environment.md)
- [Quality Gates](06-engineering/quality-gates.md)
- [Contribution Guide](06-engineering/contribution-guide.md)

### 07 — Operations & Runbooks
- [Local Development (Windows PowerShell)](07-operations/local-development.md)
- [Environment Configuration](07-operations/environment-configuration.md)
- [Docker & PostgreSQL Setup](07-operations/docker-and-postgresql.md)
- [Database Migration Runbook](07-operations/database-migration-runbook.md)
- [Backup & Recovery](07-operations/backup-and-recovery.md)
- [Troubleshooting](07-operations/troubleshooting.md)

### 08 — Milestones & Delivery Plans
- [Milestone Status](08-milestones/milestone-status.md)
- [M1 — Database Foundation](08-milestones/m1-database-foundation.md)
- [M2 — Authentication, RBAC & Audit](08-milestones/m2-authentication-rbac.md)
- [M3 — Integrity Hardening & Master APIs](08-milestones/m3-integrity-and-master-apis.md)
- [M4 — Migration 0005 Traceability Hardening](08-milestones/m4-migration-0005.md)
- [M4 Phase A — Refurbishment APIs Plan](08-milestones/m4-phase-a-plan.md)

### ADR — Architecture Decision Records
- [ADR Index](adr/README.md)

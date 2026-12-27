# Contribution Guide

## Locked Architecture Guardrails

1. **Preserve the Modular Monolith**: Do not introduce microservices, Redis, Celery, Kafka, Kubernetes, or alternative databases.
2. **Preserve the 21-Table Budget**: Implement M4–M8 within the locked 21-table schema (`users`, `audit_logs`, `vehicles`, `vehicle_registration_history`, `vendors`, `parts`, `refurb_records`, `refurb_parts`, `warranty_claims`, `service_events`, `claim_evidence`, `claim_attribution_assessments`, `claim_part_links`, `cost_entries`, `failure_patterns`, `pattern_detection_runs`, `failure_pattern_snapshots`, `pattern_evidence`, `qc_prevention_rules`, `qc_rule_versions`, `qc_rule_approvals`).
3. **Migration Immutability**: Never edit or rewrite committed migrations `0001`–`0005`. Create a sequential revision with explicit `upgrade()` and symmetrical, `CASCADE`-free `downgrade()`.
4. **Privilege Discipline**: Never grant `vutto_app` `DELETE`, `TRUNCATE`, DDL `CREATE`, or direct `UPDATE` on versioned/append-only tables; never use `vutto_migrator` credentials inside `app/`.
5. **Security & Audit Discipline**:
   - Use `ConfigDict(extra="forbid")` on all request models.
   - Lock `users FOR SHARE` first on write paths (`lock_and_verify_write_actor`) and preserve canonical lock order (`users -> vehicles ORDER BY id -> domain rows`).
   - Record every successful state mutation via `AuditService.record_event` (never commit inside `AuditService`) and verify JSONB snapshots exclude secrets.
6. **Documentation Sync**: When adding routers, schemas, migrations, or invariants, update [docs/05-api/](../05-api/api-overview.md), [docs/03-database/](../03-database/migrations.md), [docs/08-milestones/milestone-status.md](../08-milestones/milestone-status.md), and the root [README.md](../../README.md).

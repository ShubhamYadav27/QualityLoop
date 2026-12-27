# Database Roles & Privileges

Configured by [docker/postgres/init-roles.sh](../../docker/postgres/init-roles.sh) and enforced across migrations `0001`–`0005` (`DATABASE-ENFORCED`).

## Role Definitions

| Role | Attributes | Purpose |
| --- | --- | --- |
| `vutto_migrator` | `LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT` | Owns both databases (`vutto_qualityloop`, `vutto_qualityloop_test`), `public` and `qc_internal` schemas, all 21 tables, sequences, triggers, and functions. Runs Alembic migrations only. |
| `vutto_app` | `LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT` | Unprivileged runtime connection role used by FastAPI (`DATABASE_URL`), local CLI, and integration test `app_engine`/`app_session`. Has `0` role memberships (`pg_auth_members`). |
| `PUBLIC` | PostgreSQL implicit pseudo-role | `REVOKE ALL` on schemas `public`, `qc_internal`, all tables, and all functions (`PUBLIC` holds zero privileges). |

## Verified Live `vutto_app` Table Privileges (`pg_class.relacl`)

| Privilege Flag | Meaning | Tables |
| --- | --- | --- |
| `arw` | `INSERT` (`a`), `SELECT` (`r`), `UPDATE` (`w`) | `users`, `vehicles`, `vehicle_registration_history` *(update gated to close transition)*, `vendors`, `parts`, `failure_patterns`, `cost_entries` |
| `ar` | `INSERT` (`a`), `SELECT` (`r`) — zero `UPDATE` | `audit_logs`, `refurb_records`, `refurb_parts`, `warranty_claims`, `service_events` *(0005)*, `claim_evidence` *(0005)*, `claim_attribution_assessments`, `claim_part_links`, `pattern_detection_runs`, `failure_pattern_snapshots`, `pattern_evidence`, `qc_prevention_rules`, `qc_rule_versions` |
| `r` | `SELECT` (`r`) only | `qc_rule_approvals` |
| **Zero `DELETE` (`d`) / `TRUNCATE` (`D`)** | Prohibited on all 21 tables | All 21 tables |

## Function Execute Grants (`pg_proc.proacl`)

- `vutto_app` is granted `EXECUTE` **only** on:
  - `public.correct_refurb_part(...)`
  - `public.correct_refurb_record(...)`
  - `public.correct_warranty_claim(...)`
  - `public.fn_verify_assessment_by_id(uuid)`
  - `public.fn_lock_vehicle_for_assessment(uuid)`
  - `public.fn_get_assessment_source_parts(uuid)`
  - `qc_internal.qc_decide_rule_version(...)`
  - `qc_internal.qc_activate_approved_version(...)`
  - `qc_internal.qc_deactivate_active_version(...)`
  - `qc_internal.qc_retire_version(...)`
- Trigger functions (`fn_*_guard*`, `fn_prevent_*`, `fn_verify_*`, `fn_audit_*`) have `EXECUTE` revoked from both `PUBLIC` and `vutto_app`.

# Database Architecture

PostgreSQL 16 is the authoritative system of record (`DATABASE-ENFORCED`).

## Schema Partitioning

1. **`public` Schema** (owned by `vutto_migrator`):
   - **21 application tables** + Alembic's `alembic_version`.
   - `REVOKE ALL ON SCHEMA public FROM PUBLIC` and `REVOKE CREATE ON SCHEMA public FROM vutto_app` ([docker/postgres/init-roles.sh](../../docker/postgres/init-roles.sh)).
   - Houses `correct_refurb_part`, `correct_refurb_record`, `correct_warranty_claim`, trigger guard/append-only functions, and assessment helper functions.
2. **`qc_internal` Schema** (owned by `vutto_migrator`, created in `0001_initial_schema.py`):
   - `REVOKE ALL ON SCHEMA qc_internal FROM PUBLIC;` `GRANT USAGE ON SCHEMA qc_internal TO vutto_app;`
   - Houses the 4 `SECURITY DEFINER` QC lifecycle procedures (`qc_decide_rule_version`, `qc_activate_approved_version`, `qc_deactivate_active_version`, `qc_retire_version`), preventing lock inversion between `qc_prevention_rules` and `qc_rule_versions`.

## Persistence & Session Discipline

Verified in [app/db/session.py](../../app/db/session.py) and [app/db/base.py](../../app/db/base.py):

- Synchronous engine (`postgresql+psycopg://`) with `pool_pre_ping=True`.
- `sessionmaker(autoflush=False, autocommit=False, expire_on_commit=False)`.
- Standardized constraint/index naming convention (`NAMING_CONVENTION` in `Base.metadata`).
- UUIDv4 primary keys (`UUIDPrimaryKeyMixin`) and UTC `TIMESTAMPTZ` columns (`DateTime(timezone=True)`).
- INR currency stored exclusively as `NUMERIC(12, 2)` (`cost_entries.amount_inr`).

## Storage Security Model

- `vutto_migrator` owns every table, index, sequence, schema, trigger, and function.
- `vutto_app` is a `NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT` login role granted only explicit table DML (`SELECT`, `INSERT`, and `UPDATE` strictly on designated mutable tables) and `EXECUTE` on controlled `SECURITY DEFINER` / verification functions.
- No table grants `DELETE` or `TRUNCATE` to `vutto_app` or `PUBLIC`.

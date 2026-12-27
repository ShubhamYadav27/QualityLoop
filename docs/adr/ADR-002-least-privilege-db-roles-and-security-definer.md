# ADR-002: Least-Privilege DB Role Split & `SECURITY DEFINER` Mutation Boundaries

- **Status**: Documented from existing implementation (`M1`, `0001`–`0005`)

## Context
If the runtime web database user owns tables or holds `UPDATE`/`DELETE` privileges on immutable history, application bugs or SQL misuse could bypass lifecycle rules or trigger lock order deadlocks (`qc_prevention_rules` vs `qc_rule_versions`).

## Decision
Separate DDL/owner role `vutto_migrator` from unprivileged runtime role `vutto_app` (`NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT`), revoke `PUBLIC` access everywhere, deny `UPDATE` on versioned/append-only tables to `vutto_app`, and expose narrowly scoped `SECURITY DEFINER` procedures (`public.correct_*`, `qc_internal.qc_*`) owned by `vutto_migrator` with pinned `search_path`.

## Consequences
- **Security / Integrity**: `vutto_app` cannot `DISABLE TRIGGER`, `CREATE` tables, `SET ROLE vutto_migrator`, or mutate closed history.
- **Operational Consideration**: `SECURITY INVOKER` triggers run with `vutto_app` privileges (e.g., `0005` `fn_guard_versioned_source_insert` locks `vehicles FOR KEY SHARE` rather than `refurb_records FOR SHARE` because `vutto_app` lacks `UPDATE` on `refurb_records`).

## References
- [docker/postgres/init-roles.sh](../../docker/postgres/init-roles.sh), [0001](../../migrations/versions/0001_initial_schema.py), [0005](../../migrations/versions/0005_m4_traceability_hardening.py)

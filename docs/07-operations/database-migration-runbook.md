# Database Migration Runbook

Safe operational procedure for applying Alembic migrations (`vutto_migrator` role, `transaction_per_migration=True`).

## Safe Migration Procedure

1. **Verify clean Git baseline**:
   ```powershell
   git status --short; git branch --show-current; git rev-parse HEAD
   ```
2. **Verify migration target URL points to intended database** (check `MIGRATION_DATABASE_URL` in `.env` uses `vutto_migrator` and target database name).
3. **Backup prior to migration** *(mandatory if production/persistent staging data exists later; synthetic local dev currently has disposable local data)*:
   - Write `/tmp/backup_pre_migration.dump` inside the `vutto-qualityloop-postgres` container and copy it to `.\backup_pre_migration.dump` on the host with `docker cp`. Avoid PowerShell 5.1 `<` or `>` redirection on binary `-Fc` dumps because `<` is unsupported and `>` corrupts binary streams via text encoding:
   ```powershell
   docker exec vutto-qualityloop-postgres pg_dump -U vutto_migrator -Fc -d vutto_qualityloop -f /tmp/backup_pre_migration.dump
   docker cp vutto-qualityloop-postgres:/tmp/backup_pre_migration.dump .\backup_pre_migration.dump
   ```
4. **Verify current revision and single head**:
   ```powershell
   .\.venv\Scripts\alembic.exe current
   .\.venv\Scripts\alembic.exe heads
   ```
5. **Apply migration**:
   ```powershell
   .\.venv\Scripts\alembic.exe upgrade head
   ```
6. **Verify live PostgreSQL catalog**:
   - Confirm `public.alembic_version` equals expected head (`0005_m4_traceability_hardening`).
   - Confirm application table count remains `21`.
   - Confirm triggers enabled (`tgenabled = 'O'`) and `vutto_app` privileges match least-privilege grants.
7. **Run regression tests against isolated `*_test` DB**:
   ```powershell
   .\.venv\Scripts\pytest.exe -v
   ```
8. **Rollback Limitations**:
   - **Never run `alembic downgrade base`** against a populated database (`0001` downgrade drops all `21` tables and `qc_internal` schema!).
   - Point downgrades (e.g., `0005 -> 0004`) preserve data, triggers, and grants cleanly without `CASCADE`, unless new rows violate pre-downgrade constraints or subsequent revisions introduced incompatible semantics.
   - Pre-migration `DO $$` data audits in `0002`, `0004`, and `0005` fail loudly (`23514`) and roll back atomically if existing data violates invariants; never silently delete/rewrite data to force a migration to pass.

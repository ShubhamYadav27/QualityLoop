# Backup & Recovery (Local Prototype Scope)

> **Prototype Disclaimer**: No production deployment or managed cloud backup pipeline exists in this repository. The guidance below documents local Docker PostgreSQL volume recovery only.

## Logical Backups (`pg_dump` / `pg_restore`)

> **Windows PowerShell 5.1 Warning**: Do **not** use host-shell `<` or `>` redirection with binary PostgreSQL custom-format (`-Fc`) dumps in Windows PowerShell 5.1. PowerShell 5.1 rejects `<` as unsupported (`The '<' operator is reserved for future use`) and routes `>` through text encoding (`Out-File`), corrupting binary `-Fc` archives. Always write the archive inside the container (`/tmp/*.dump`) and transfer it explicitly with `docker cp`.

- **Dump (`vutto_migrator` custom format)**:
  1. Write `/tmp/vutto_qualityloop_backup.dump` inside the `vutto-qualityloop-postgres` container.
  2. Copy the binary dump file from the container to `.\vutto_qualityloop_backup.dump` in the host working directory via `docker cp`:
  ```powershell
  docker exec vutto-qualityloop-postgres pg_dump -U vutto_migrator -Fc -d vutto_qualityloop -f /tmp/vutto_qualityloop_backup.dump
  docker cp vutto-qualityloop-postgres:/tmp/vutto_qualityloop_backup.dump .\vutto_qualityloop_backup.dump
  ```
- **Restore into a fresh database** (ensure roles `vutto_migrator` and `vutto_app` exist first via `init-roles.sh`):
  1. Copy `.\vutto_qualityloop_backup.dump` from the host into `/tmp/vutto_qualityloop_backup.dump` inside `vutto-qualityloop-postgres`.
  2. Run `pg_restore` against the container-local path:
  ```powershell
  docker cp .\vutto_qualityloop_backup.dump vutto-qualityloop-postgres:/tmp/vutto_qualityloop_backup.dump
  docker exec vutto-qualityloop-postgres pg_restore -U vutto_migrator -d vutto_qualityloop --no-owner --role=vutto_migrator /tmp/vutto_qualityloop_backup.dump
  ```

## Rebuilding Local Docker Volume From Scratch
If local synthetic volume `vutto_qualityloop_pgdata` becomes corrupted:
```powershell
docker-compose down -v
docker-compose up -d --wait
.\.venv\Scripts\alembic.exe upgrade head
```
This destroys all local synthetic rows and re-initializes both `vutto_qualityloop` and `vutto_qualityloop_test` cleanly via `init-roles.sh` + Alembic `0001`–`0005`.

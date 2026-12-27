# Docker & PostgreSQL 16 Infrastructure

Defined in [docker-compose.yml](../../docker-compose.yml) and [docker/postgres/init-roles.sh](../../docker/postgres/init-roles.sh).

## Container Configuration (`postgres:16-alpine`)

- **Container Name**: `vutto-qualityloop-postgres`
- **Bind Address**: `127.0.0.1:${POSTGRES_PORT:-5432}:5432` (localhost-only exposure)
- **Persistent Volume**: `vutto_qualityloop_pgdata` mounted at `/var/lib/postgresql/data`
- **Healthcheck**: `pg_isready -U ${POSTGRES_USER:-postgres} -d ${POSTGRES_DB:-vutto_qualityloop}` every `5s` (`retries: 10`)

## Role & Database Bootstrap (`docker/postgres/init-roles.sh`)

Executed on initial volume creation:
1. Creates `vutto_migrator` and `vutto_app` with `LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT`.
2. Transfers ownership of `vutto_qualityloop` to `vutto_migrator` and creates `vutto_qualityloop_test` owned by `vutto_migrator`.
3. Inside both `vutto_qualityloop` and `vutto_qualityloop_test`:
   - `ALTER SCHEMA public OWNER TO vutto_migrator`
   - `REVOKE ALL ON SCHEMA public FROM PUBLIC`
   - `REVOKE CREATE ON SCHEMA public FROM vutto_app`
   - `GRANT ALL ON SCHEMA public TO vutto_migrator`
   - `GRANT USAGE ON SCHEMA public TO vutto_app`

## Useful Read-Only Inspection Commands

```powershell
docker ps --filter "name=vutto-qualityloop-postgres"
docker exec vutto-qualityloop-postgres psql -U vutto_migrator -d vutto_qualityloop -c "SELECT version();"
docker exec vutto-qualityloop-postgres psql -U vutto_migrator -d vutto_qualityloop -c "SELECT version_num FROM public.alembic_version;"
```

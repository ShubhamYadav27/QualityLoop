#!/bin/sh
set -eu

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "postgres" \
  -v migrator_user="$POSTGRES_MIGRATOR_USER" \
  -v migrator_pass="$POSTGRES_MIGRATOR_PASSWORD" \
  -v app_user="$POSTGRES_APP_USER" \
  -v app_pass="$POSTGRES_APP_PASSWORD" \
  -v main_db="$POSTGRES_DB" \
  -v test_db="$POSTGRES_TEST_DB" <<'EOSQL'
SELECT format(
  'CREATE ROLE %I WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD %L',
  :'migrator_user', :'migrator_pass'
)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'migrator_user')\gexec

SELECT format(
  'CREATE ROLE %I WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD %L',
  :'app_user', :'app_pass'
)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'app_user')\gexec

SELECT format('ALTER DATABASE %I OWNER TO %I', :'main_db', :'migrator_user')\gexec

SELECT format('CREATE DATABASE %I OWNER %I', :'test_db', :'migrator_user')
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'test_db')\gexec
EOSQL

for db in "$POSTGRES_DB" "$POSTGRES_TEST_DB"; do
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$db" \
    -v migrator_user="$POSTGRES_MIGRATOR_USER" \
    -v app_user="$POSTGRES_APP_USER" <<'EOSQL'
SELECT format('ALTER SCHEMA public OWNER TO %I', :'migrator_user')\gexec
REVOKE ALL ON SCHEMA public FROM PUBLIC;
SELECT format('REVOKE CREATE ON SCHEMA public FROM %I', :'app_user')\gexec
SELECT format('GRANT ALL ON SCHEMA public TO %I', :'migrator_user')\gexec
SELECT format('GRANT USAGE ON SCHEMA public TO %I', :'app_user')\gexec
EOSQL
done

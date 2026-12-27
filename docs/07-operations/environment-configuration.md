# Environment Configuration Reference

Defined in [app/core/config.py](../../app/core/config.py) and [.env.example](../../.env.example).

| Variable | Type / Constraint | Default / Example | Notes |
| --- | --- | --- | --- |
| `APP_ENV` | `"local" \| "test" \| "staging" \| "production"` | `local` | `staging`/`production` reject placeholder secrets & `DEBUG=true`; `production` disables `/docs` & `/redoc`; CLI bootstrap requires `local`/`test` |
| `APP_NAME` | `str` | `Vutto QualityLoop` | FastAPI OpenAPI title |
| `APP_VERSION` | `str` | `0.1.0` | FastAPI OpenAPI version |
| `DEBUG` | `bool` | `false` | Must be `false` in `staging`/`production` |
| `POSTGRES_USER` | `str` | `postgres` | Superuser inside Docker Compose init only |
| `POSTGRES_PASSWORD` | required env | *(set in `.env`)* | Required by `docker-compose.yml` |
| `POSTGRES_DB` | `str` | `vutto_qualityloop` | Primary dev database |
| `POSTGRES_TEST_DB` | `str` | `vutto_qualityloop_test` | Isolated test database created by `init-roles.sh` |
| `POSTGRES_PORT` | `int` | `5432` | Bound strictly to `127.0.0.1` |
| `POSTGRES_MIGRATOR_USER` | `str` | `vutto_migrator` | Schema & object owner |
| `POSTGRES_MIGRATOR_PASSWORD` | required env | *(set in `.env`)* | Required by `docker-compose.yml` |
| `POSTGRES_APP_USER` | `str` | `vutto_app` | Unprivileged runtime role |
| `POSTGRES_APP_PASSWORD` | required env | *(set in `.env`)* | Required by `docker-compose.yml` |
| `DATABASE_URL` | `SecretStr` (`postgresql+psycopg://`) | `vutto_app` @ `vutto_qualityloop` | Synchronous psycopg v3 URL used by FastAPI & CLI |
| `MIGRATION_DATABASE_URL` | optional `SecretStr` (`postgresql+psycopg://`) | `vutto_migrator` @ `vutto_qualityloop` | Used by Alembic (`migrations/env.py`) |
| `TEST_DATABASE_URL` | optional `SecretStr` (`*_test`) | `vutto_app` @ `vutto_qualityloop_test` | Required by `pytest`; must contain `_test` |
| `TEST_MIGRATION_DATABASE_URL` | optional `SecretStr` (`*_test`) | `vutto_migrator` @ `vutto_qualityloop_test` | Required by `pytest`; must contain `_test` |
| `JWT_SECRET_KEY` | `SecretStr` (`>= 32` chars) | *(random >= 32 chars)* | Placeholder strings blocked in `staging`/`production` |
| `JWT_ALGORITHM` | `Literal["HS256"]` | `HS256` | Non-HS256 algorithms rejected at startup |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | `int` (`5..1440`) | `30` | Access token TTL |
| `JWT_ISSUER` | `str` (`1..128`, non-blank) | `vutto-qualityloop` | Enforced on `jwt.decode` |
| `JWT_AUDIENCE` | `str` (`1..128`, non-blank) | `vutto-qualityloop-api` | Enforced on `jwt.decode` |
| `VUTTO_BOOTSTRAP_ADMIN_PASSWORD` | process env (optional) | *(not in `.env`)* | Transient password env var read by `app.cli bootstrap-admin`; clear immediately after use |

Never place real credentials in documentation, tests, or `.env.example`.

# Application Architecture

## Package Layout (`app/`)

- [app/main.py](../../app/main.py): Constructs `FastAPI`, calls `import_all_models()`, disables `/docs` and `/redoc` when `APP_ENV == "production"`, and mounts `api_v1_router` under `/api/v1`.
- [app/api/dependencies.py](../../app/api/dependencies.py): `HTTPBearer(auto_error=False)`, `get_current_user`, and `require_roles(...)`.
- [app/api/v1/](../../app/api/v1/__init__.py): `health`, `auth`, `users`, `audit`, `vehicles`, `vendors`, `parts`.
- [app/schemas/](../../app/schemas/): Strict Pydantic v2 `ConfigDict(extra="forbid")` request contracts + `from_attributes=True` response schemas + `{items, total, limit, offset}` list envelopes.
- [app/services/](../../app/services/): Explicit static-method services (`UserService`, `VehicleService`, `VendorService`, `PartService`, `AuditService`, plus `authenticate_user` and `pg_errors`). There is **no separate repository layer**; queries live cleanly in services.
- [app/core/](../../app/core/): Typed settings (`Settings`), security (`Argon2id`/`HS256`), roles (`UserRole`), and identifier normalization (`normalization.py`).

## FastAPI Request Lifecycle

```mermaid
sequenceDiagram
    participant C as Client
    participant R as FastAPI Router (/api/v1/*)
    participant P as Pydantic v2 Schema
    participant D as Auth/RBAC Dependency
    participant S as Domain Service
    participant DB as PostgreSQL (vutto_app)

    C->>R: HTTP Request + Bearer JWT
    R->>D: get_current_user / require_roles
    D->>D: decode_access_token (HS256, exp/nbf/iss/aud/sub/token_type)
    D->>DB: SELECT * FROM public.users WHERE id = sub
    DB-->>D: Live User (check exists, is_active, role)
    R->>P: Validate body (extra="forbid", normalize codes/plates)
    P-->>R: Validated payload (or HTTP 422)
    R->>S: Execute business method(db, payload, actor)
    S->>DB: SELECT users FOR SHARE -> Lock/Read/Write + AuditLog flush
    S->>DB: COMMIT (or ROLLBACK on conflict/error)
    DB-->>S: Committed rows
    S-->>R: ORM entity / paginated rows
    R-->>C: Response schema (HTTP 200/201/4xx)
```

## Router → Schema → Service → Database Flow

```mermaid
flowchart LR
    Router["app/api/v1/*.py<br/>Route + Role Dependency + HTTP Error Mapping"]
    Schema["app/schemas/*.py<br/>Pydantic v2 extra=forbid + normalization validators"]
    Service["app/services/*_service.py<br/>Actor FOR SHARE + Domain Locks + SQLSTATE Decoding"]
    Audit["app/services/audit_service.py<br/>Sanitize JSONB + db.add + db.flush (never commits)"]
    PG["PostgreSQL 16<br/>Constraints, Triggers, Partial Unique Indexes"]

    Router --> Schema --> Service
    Service --> Audit --> PG
    Service --> PG
```

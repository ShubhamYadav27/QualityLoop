# Health & Authentication Endpoints

Verified in [app/api/v1/health.py](../../app/api/v1/health.py), [app/api/v1/auth.py](../../app/api/v1/auth.py), [app/schemas/health.py](../../app/schemas/health.py), and [app/schemas/auth.py](../../app/schemas/auth.py).

---

## `GET /api/v1/health/live`
- **Purpose**: Confirm FastAPI process liveness without touching PostgreSQL (`IMPLEMENTED` / `TESTED`).
- **Authentication**: None.
- **Response (`200 OK`, `LivenessResponse`)**: `{"status": "alive"}`.

## `GET /api/v1/health/ready`
- **Purpose**: Verify PostgreSQL connectivity via `SELECT 1` on `get_db()` (`IMPLEMENTED` / `TESTED`).
- **Authentication**: None.
- **Responses**:
  - `200 OK` (`ReadinessResponse`): `{"status": "ready", "database": "connected"}`
  - `503 Service Unavailable`: `{"status": "not_ready", "database": "unavailable"}` when `SQLAlchemyError` occurs.

---

## `POST /api/v1/auth/login`
- **Purpose**: Verify username or email (`strip().lower()`) + password against Argon2id hash and issue HS256 bearer access JWT (`IMPLEMENTED` / `TESTED`).
- **Authentication**: None.
- **Request (`LoginRequest`, `extra="forbid"`)**:
  - `identifier`: `str` (`1..255`, normalized lowercase, non-blank)
  - `password`: `str` (`1..128`)
- **Response (`200 OK`, `TokenResponse`)**:
  - `access_token`: signed HS256 JWT
  - `token_type`: `"bearer"`
  - `expires_in`: integer seconds (`jwt_access_token_expire_minutes * 60`)
- **Errors**:
  - `401 Unauthorized` (`WWW-Authenticate: Bearer`): unknown identifier (after dummy Argon2id verification) or wrong password.
  - `403 Forbidden`: valid credentials belonging to a deactivated account (`is_active = false`).
  - `422 Unprocessable Entity`: malformed JSON or blank identifier.
- **DB / Audit Effects**: Read-only `SELECT` on `public.users`; writes no `audit_logs` entry.

## `GET /api/v1/auth/me`
- **Purpose**: Return current database-backed active user profile (`IMPLEMENTED` / `TESTED`).
- **Authentication / Role**: `get_current_user` (any active role).
- **Response (`200 OK`, `AuthenticatedUserResponse`)**: `id`, `username`, `email`, `role`, `is_active`, `created_at` (never returns `password_hash`).
- **Errors**: `401 Unauthorized` (missing/invalid/expired token or deleted user), `403 Forbidden` (inactive user).

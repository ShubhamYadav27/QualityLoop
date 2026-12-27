# Audit Endpoints (`/api/v1/audit-logs`)

Verified in [app/api/v1/audit.py](../../app/api/v1/audit.py), [app/schemas/audit.py](../../app/schemas/audit.py), and [app/services/audit_service.py](../../app/services/audit_service.py).

---

## `GET /api/v1/audit-logs`
- **Purpose**: Read-only filtered query over immutable `public.audit_logs` (`IMPLEMENTED` / `TESTED`).
- **Authentication & Role**: Active user with role in `AUDIT_LOG_READ_ROLES = {ADMIN, ANALYST, QC_REVIEWER}`. **`READ_ONLY` is denied (`403 Forbidden`)** (`TESTED`).
- **Query Parameters**:
  - `entity_type`: `str | None` (`1..64`)
  - `entity_id`: `uuid.UUID | None`
  - `actor_user_id`: `uuid.UUID | None`
  - `action`: `str | None` (`1..64`)
  - `from_ts`: `datetime | None`
  - `to_ts`: `datetime | None`
  - `limit`: `int` (`1..100`, default `50`)
  - `offset`: `int` (`>= 0`, default `0`)
- **Validation**: If both `from_ts` and `to_ts` are provided and `from_ts > to_ts`, returns `422 Unprocessable Entity`.
- **Response (`200 OK`, `AuditLogListResponse`)**:
  - `items`: list of `AuditLogResponse` (`id`, `actor_user_id`, `actor_role`, `action`, `entity_type`, `entity_id`, `reason`, `before_state`, `after_state`, `created_at`) ordered by `(created_at DESC, id DESC)`.
  - `total`, `limit`, `offset`.
- **Write Endpoints**: None (direct writes via API do not exist; `audit_logs` is append-only).

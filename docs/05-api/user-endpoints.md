# User Management Endpoints (`/api/v1/users`)

Verified in [app/api/v1/users.py](../../app/api/v1/users.py), [app/schemas/users.py](../../app/schemas/users.py), and [app/services/user_service.py](../../app/services/user_service.py). All endpoints require `ADMIN` (`require_roles((UserRole.ADMIN,))`).

---

## `POST /api/v1/users`
- **Purpose**: Provision a new user with Argon2id hash and atomic `USER_CREATED` audit record (`IMPLEMENTED` / `TESTED`).
- **Request (`UserCreateRequest`, `extra="forbid"`)**:
  - `username`: `str` (`3..64`, lowercase `[a-z0-9][a-z0-9._-]{2,63}`)
  - `email`: `str` (`5..255`, normalized lowercase email pattern)
  - `password`: `str` (`12..128`, requires uppercase, lowercase, digit, symbol, no `\x00`)
  - `role`: `ADMIN | ANALYST | QC_REVIEWER | READ_ONLY`
  - `is_active`: `bool` (default `true`)
  - `reason`: `str | None` (`<= 500`, trimmed non-blank if given)
- **Response (`201 Created`, `UserResponse`)**: `id`, `username`, `email`, `role`, `is_active`, `created_at`.
- **Errors**: `401`, `403` (non-`ADMIN` or actor demoted/deactivated during `FOR SHARE` lock), `409` (`23505` duplicate username/email), `422`.
- **Audit**: `USER_CREATED` (`entity_type="user"`), snapshot omits `password_hash`.

## `GET /api/v1/users`
- **Purpose**: List users newest-first with optional filters (`role`, `is_active`) and bounded pagination (`limit=1..100` default `50`, `offset >= 0`) (`IMPLEMENTED` / `TESTED`).
- **Response (`200 OK`, `UserListResponse`)**: `{items, total, limit, offset}`.

## `GET /api/v1/users/{user_id}`
- **Purpose**: Fetch user by UUID (`IMPLEMENTED` / `TESTED`).
- **Response (`200 OK`, `UserResponse`)** or `404 Not Found`.

## `PATCH /api/v1/users/{user_id}`
- **Purpose**: Update `role` and/or `is_active` atomically with admin-safety checks (`IMPLEMENTED` / `TESTED`).
- **Request (`UserUpdateRequest`, `extra="forbid"`)**: `role | None`, `is_active | None` (at least one required), mandatory non-blank `reason` (`1..500`).
- **Response (`200 OK`, `UserResponse`)**: returns updated user (unchanged state rolls back with zero audit log).
- **Concurrency & Safety**: Locks target, actor, and all active `ADMIN` rows `ORDER BY id ASC FOR UPDATE`. Rejects self-deactivation/self-demotion and last-active-admin removal with `409 Conflict` (`AdminSafetyError`).
- **Audit**: Emits `USER_ROLE_CHANGED`, `USER_ACTIVATED`, `USER_DEACTIVATED`, or `USER_LIFECYCLE_UPDATED`.

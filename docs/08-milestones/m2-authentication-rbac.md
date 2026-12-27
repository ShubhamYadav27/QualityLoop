# M2 — Authentication, RBAC & Audit Foundation

**Status:** `IMPLEMENTED` / `TESTED` | **Commit:** `f2661bf` | **Migrations:** None (reused M1 `users` and `audit_logs`)

## Delivered Scope

- **Password Security**: Argon2id hashing (`argon2-cffi`), constant-time verification, dummy password verification on unknown login identifiers, documented password policy (`12`–`128` chars, 4 character classes, no null bytes), normalized `strip().lower()` usernames/emails.
- **Strict HS256 JWT**: `algorithms=["HS256"]`, mandatory validation of `sub` (UUID), `exp`, `iat`, `nbf`, `iss`, `aud`, and `token_type = "access"`, rejecting boolean/non-finite timestamps.
- **Endpoints**:
  - `POST /api/v1/auth/login`, `GET /api/v1/auth/me`
  - `ADMIN`-only `/api/v1/users`, `/api/v1/users/{user_id}` (`POST`, `GET`, `PATCH`)
  - Restricted `GET /api/v1/audit-logs` (`ADMIN`, `ANALYST`, `QC_REVIEWER`; `READ_ONLY` denied `403`)
- **Concurrency & Safety**: `UserService.create_user` locks actor `FOR SHARE`; `UserService.update_user_lifecycle` locks actor, target, and all active `ADMIN` rows `ORDER BY id ASC FOR UPDATE` preventing self-lockout and last-admin removal.
- **Transactional Audit Service**: Recursive `_sanitize_audit_payload` blocking credential keys across dicts/lists/tuples at any depth, atomic `db.flush()` inside caller transactions, and local-only `python -m app.cli bootstrap-admin` guarded by `APP_ENV in ("local", "test")` + `pg_advisory_xact_lock`.

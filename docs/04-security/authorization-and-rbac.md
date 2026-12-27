# Authorization & Role-Based Access Control (RBAC)

Verified in [app/core/roles.py](../../app/core/roles.py), [app/api/dependencies.py](../../app/api/dependencies.py), [app/services/pg_errors.py](../../app/services/pg_errors.py), and integration tests.

## Approved Roles (`users.ck_users_role_valid`)

| Role | Constants Membership | Current Implemented Permissions (`M1`–`M3`) | Future DB-Function Permissions (`M4`–`M8`) |
| --- | --- | --- | --- |
| **`ADMIN`** | `SOURCE_CORRECTION_ROLES`, `QC_DECISION_ROLES`, `AUDIT_LOG_READ_ROLES` | Full user provisioning & lifecycle (`POST/GET/PATCH /users`), read `GET /audit-logs`, write & read Vehicles, Registrations, Vendors, Parts (`TESTED`) | Authorized inside `public.correct_*` & `qc_internal.qc_*` (`DATABASE-ENFORCED`) |
| **`ANALYST`** | `SOURCE_CORRECTION_ROLES`, `AUDIT_LOG_READ_ROLES` | `GET /auth/me`, read `GET /audit-logs`, write & read Vehicles, Registrations, Vendors, Parts (`TESTED`); **denied** `/users*` (`403`) | Authorized inside `public.correct_*` (`DATABASE-ENFORCED`); **denied** `qc_internal.qc_decide_rule_version` (`TESTED` in `test_schema_and_invariants.py`) |
| **`QC_REVIEWER`** | `QC_DECISION_ROLES`, `AUDIT_LOG_READ_ROLES` | `GET /auth/me`, read `GET /audit-logs`, read-only Vehicles, Registrations, Vendors, Parts (`TESTED`); **denied** all M3 POST/PATCH writes (`403`) and `/users*` (`403`) | Authorized inside `qc_internal.qc_*` (`DATABASE-ENFORCED`); **denied** `public.correct_*` |
| **`READ_ONLY`** | None | `GET /auth/me`, read-only Vehicles, Registrations, Vendors, Parts (`TESTED`); **denied** all writes (`403`), **denied** `/users*` (`403`), **denied** `GET /audit-logs` (`403`) | Denied both `public.correct_*` & `qc_internal.qc_*` |

## Actor Spoofing & TOCTOU Protection (`IMPLEMENTED` / `TESTED`)

1. **Request Schema Hardening**: Every write request schema configures `ConfigDict(extra="forbid")`, rejecting spoofed fields (`actor_user_id`, `actor_id`, `recorded_by`, `created_at`, `id`) with HTTP `422` (`TESTED` in `test_security.py` and `test_normalization.py`).
2. **In-Transaction Actor Revalidation (`FOR SHARE`)**:
   - `UserService.create_user` locks `users(actor.id) FOR SHARE` before inserting a user (`TESTED` in `test_auth_rbac_audit.py`).
   - `UserService.update_user_lifecycle` locks actor, target, and all active `ADMIN` rows in ascending UUID order `FOR UPDATE`, preventing self-demotion/self-deactivation, last-admin lockout, and demotion races (`TESTED`).
   - M3 write services (`VehicleService`, `VendorService`, `PartService`) call `lock_and_verify_write_actor(db, actor)` ([app/services/pg_errors.py](../../app/services/pg_errors.py#L23-L39)), locking `users(actor.id) FOR SHARE` and re-verifying `is_active` and `role in SOURCE_CORRECTION_ROLES` inside the write transaction (`TESTED` in `test_vehicles_vendors_parts.py`).
3. **Database-Layer Actor Verification**: `public.correct_*` and `qc_internal.qc_*` `SECURITY DEFINER` procedures re-query `public.users` (`correct_warranty_claim` uses `FOR SHARE` as of `0005`) and reject unauthorized/inactive actors with `42501`.

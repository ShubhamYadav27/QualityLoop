# ADR-005: Application-Layer JWT Identity & Transactional `FOR SHARE` Locking Over Shared DB Pool

- **Status**: Documented from existing implementation (`M2`, commit `f2661bf`; `M3`, commit `d7f655f`)

## Context
FastAPI shares one `vutto_app` PostgreSQL credential across all users. Relying solely on decoded JWT claims without database revalidation leaves a TOCTOU window if an administrator deactivates or demotes a caller mid-request.

## Decision
Resolve `User` from `public.users` on every authenticated request (`get_current_user`), forbid client-supplied actor fields (`ConfigDict(extra="forbid")`), acquire `FOR SHARE` on `public.users WHERE id = actor.id` inside write transactions (`lock_and_verify_write_actor`), and re-check `users` inside `SECURITY DEFINER` SQL procedures.

## Consequences
- Closes HTTP-to-DB actor TOCTOU races (`TESTED` in `test_auth_rbac_audit.py` and `test_vehicles_vendors_parts.py`).
- Assumes FastAPI itself is trusted to pass the authenticated `actor.id` over the shared `vutto_app` pool.

## References
- [app/api/dependencies.py](../../app/api/dependencies.py), [app/services/pg_errors.py](../../app/services/pg_errors.py), [app/services/user_service.py](../../app/services/user_service.py)

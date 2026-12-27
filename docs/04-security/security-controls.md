# Security Controls & Trust Boundaries

## Architectural Trust Boundary: Shared `vutto_app` Connection Pool

> **Critical Boundary**: FastAPI connects to PostgreSQL via a single shared unprivileged database role (`vutto_app`). PostgreSQL itself does **not** verify JWT signatures and cannot independently establish which human principal owns a connection.

Defense-in-depth across this boundary works as follows:

1. **Application Identity Boundary (`APPLICATION-ENFORCED`)**:
   - FastAPI verifies the HS256 JWT (`decode_access_token`) and resolves `User` from `public.users`.
   - Every write service locks `public.users WHERE id = actor.id FOR SHARE` (or `ORDER BY id FOR UPDATE` in `update_user_lifecycle`) before committing any domain or audit row.
2. **PostgreSQL Authoritative Boundary (`DATABASE-ENFORCED`)**:
   - `vutto_app` cannot `UPDATE` or `DELETE` `audit_logs`, `service_events`, `claim_evidence`, `refurb_records`, `refurb_parts`, `warranty_claims`, `claim_attribution_assessments`, `claim_part_links`, `pattern_*`, `qc_*` tables, or closed `vehicle_registration_history` rows.
   - Controlled procedures (`public.correct_*`, `qc_internal.qc_*`) take `p_actor_id` and re-verify existence, `is_active = true`, and authorized role in `public.users`.
   - `vutto_app` cannot `CREATE` objects in `public` or `qc_internal`, cannot `TRUNCATE`, cannot `DISABLE TRIGGER`, and cannot `SET ROLE vutto_migrator` (`TESTED`).

## Secret & Environment Controls (`IMPLEMENTED`)

- **No Committed Credentials**: `.gitignore` excludes `.env`; `.env.example` holds placeholder strings (`TESTED` in `test_gitignore_excludes_dotenv`).
- **Startup Secret Validation**: `Settings` ([app/core/config.py](../../app/core/config.py)) rejects `< 32`-char JWT secrets, non-`HS256` algorithms, non-`postgresql+psycopg://` DB URLs, and rejects `DEBUG=true` or placeholder secret markers in `staging` / `production` (`TESTED`).
- **Local-Only Admin Bootstrap ([app/cli.py](../../app/cli.py))**: Refuses execution when `APP_ENV not in ("local", "test")`, serializes concurrent runs with `pg_advisory_xact_lock`, and refuses creation if any `ADMIN` already exists (`TESTED`).
- **Swagger / ReDoc Gating**: [app/main.py](../../app/main.py) sets `docs_url=None, redoc_url=None` when `APP_ENV == "production"`.

## Honest Security Disclaimer

This prototype is **not** production-hardened or externally audited/certified: there is no API rate limiting, no token revocation/blocklist prior to `exp`, no refresh token rotation, no HTTPS/TLS termination layer inside the repo, and no multi-tenant isolation.

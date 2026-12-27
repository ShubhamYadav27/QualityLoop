# Audit Logging & Payload Sanitization

Verified in [app/services/audit_service.py](../../app/services/audit_service.py), [app/api/v1/audit.py](../../app/api/v1/audit.py), and [tests/unit/test_security.py](../../tests/unit/test_security.py).

## Transactional Atomicity (`IMPLEMENTED` / `TESTED`)

- `AuditService.record_event(...)` creates an `AuditLog` ORM instance, sanitizes `before_state` and `after_state`, calls `db.add(entry)` and `db.flush()`, and **never calls `db.commit()`**.
- Business services commit only after both domain mutation and `AuditLog` flush succeed; any failure triggers `db.rollback()`, ensuring failed operations leave zero orphan audit rows (`TESTED` across M2 & M3 suites).
- No-op PATCH requests (`PATCH /users/{id}`, `PATCH /vendors/{id}`, `PATCH /parts/{id}`) and same-plate conflicts (`POST /vehicles/{id}/registrations`) roll back and emit zero spurious audit entries (`TESTED`).
- SQL `SECURITY DEFINER` procedures (`correct_refurb_part`, `correct_refurb_record`, `correct_warranty_claim`, `qc_internal.qc_*`) insert directly into `public.audit_logs` within the same database transaction.

## Recursive JSONB Sanitizer (`_sanitize_audit_payload`)

- Recursively traverses `dict`, `list`, and `tuple` values at arbitrary nesting depth without mutating caller inputs (`TESTED`).
- Normalizes keys (`_NON_ALNUM_RE` + camelCase/punctuation tokenization) and raises `ValueError` if any forbidden credential-bearing key is encountered (`password`, `plain_password`, `password_hash`, `password_digest`, `passphrase`, `secret`, `secret_key`, `jwt_secret`, `jwt_secret_key`, `signing_key`, `client_secret`, `api_key`, `x_api_key`, `token`, `access_token`, `refresh_token`, `id_token`, `auth_token`, `bearer_token`, `bearer`, `authorization`, `auth_header`, `credential`, `credentials`, `private_key`, plus trailing-token/pair heuristics) while preserving benign business counters like `token_count` (`TESTED`).
- Non-JSON-serializable leaf objects are **not** silently stringified (`test_audit_sanitizer_jsonb_tuple_and_unsupported_object_persistence`).

### Documented Limitation
- Structured payload sanitization inspects JSONB keys only; free-form prose in `reason` is **not** scanned for accidental secrets (documented explicitly in [audit_service.py](../../app/services/audit_service.py#L23)).

## Recorded Audit Actions Inventory

- **Application-layer (`M2`–`M3`)**: `USER_CREATED`, `USER_ROLE_CHANGED`, `USER_ACTIVATED`, `USER_DEACTIVATED`, `USER_LIFECYCLE_UPDATED`, `VEHICLE_CREATED`, `VEHICLE_REGISTRATION_ASSIGNED`, `VEHICLE_REGISTRATION_REPLACED`, `VENDOR_CREATED`, `VENDOR_UPDATED`, `PART_CREATED`, `PART_UPDATED`.
- **Database `SECURITY DEFINER` (`0001`–`0005`)**: `REFURB_RECORD_CORRECTED`, `REFURB_PART_CORRECTED`, `WARRANTY_CLAIM_CORRECTED` (`0005` adds complete `status`, `vehicle_id`, `refurb_record_id`, `failure_category`, `failure_occurred_at` before/after diff), `PART_ADDED_AFTER_ASSESSMENT`, and `qc_internal` QC lifecycle audit actions.

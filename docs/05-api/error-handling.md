# Error Handling & SQLSTATE Mapping

## Standard HTTP Status Semantics

| HTTP Status | Meaning in Vutto QualityLoop | Typical Causes |
| --- | --- | --- |
| `401 Unauthorized` | Authentication required or token/subject invalid | Missing Bearer header, expired/tampered JWT, wrong `iss`/`aud`/`token_type`, unknown user UUID, wrong login credentials (`WWW-Authenticate: Bearer`) |
| `403 Forbidden` | Authenticated principal disallowed | Inactive account (`is_active=false`), insufficient role (`require_roles`), or actor demoted/deactivated inside `FOR SHARE` write lock (`UnauthorizedActorError` / `UnauthorizedWriteActorError`) |
| `404 Not Found` | Target entity UUID does not exist | Missing `user_id`, `vehicle_id`, `vendor_id`, or `part_id` |
| `409 Conflict` | Domain conflict, uniqueness collision, or deadlock | Duplicate username/email/code/VIN/SKU, active plate already assigned, same-active-plate no-op, admin self/last-admin safety, PostgreSQL `40P01` deadlock (`ConcurrentConflictError`) |
| `422 Unprocessable Entity` | Input validation or extra-field failure | Pydantic `extra="forbid"`, malformed identifier/password policy, `from_ts > to_ts`, invalid filter query parameter |
| `503 Service Unavailable` | Dependency unreachable | `GET /api/v1/health/ready` when `SELECT 1` fails |

## Constraint-Scoped PostgreSQL Error Decoding ([app/services/pg_errors.py](../../app/services/pg_errors.py))

Rather than catching `IntegrityError` blindly, M3 services call `extract_pg_error_info(exc)` → `(sqlstate, constraint_name)`:

- **`sqlstate == "23505"`** (unique violation): Mapped **only** when `constraint_name` matches known business uniqueness constraints (`uq_vehicles_vehicle_code`, `ix_vehicles_vin_normalized_unique`, `ix_vehicles_curr_reg_normalized_unique`, `ix_veh_reg_hist_unique_active_plate`, `uq_vendors_vendor_code`, `uq_parts_part_sku`). Unmatched `23505` or unexpected DB errors propagate without mislabeling.
- **`sqlstate == "40P01"`** (`is_deadlock_error`): Rolls back and raises `ConcurrentConflictError` → `409 Conflict` (`"Concurrent update conflict; please retry the request."`).
- **Database Correction Function SQLSTATEs (`0002`–`0005`, planned M4 integration)**:
  - `P0002`: target versioned record not found
  - `P0003`: target versioned record already superseded
  - `22023`: blank `correction_reason` or invalid `removal_reason` parameter
  - `23514`: CHECK / lifecycle / cross-vehicle / post-attribution invariant violation
  - `42501`: unauthorized actor or append-only DML attempt

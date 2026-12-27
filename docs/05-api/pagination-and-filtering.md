# Pagination & Filtering Conventions

## Paginated Response Envelope (`IMPLEMENTED`)

All collection endpoints (`GET /api/v1/users`, `/audit-logs`, `/vehicles`, `/vehicles/{id}/registrations`, `/vendors`, `/parts`) share an identical bounded pagination envelope:

```json
{
  "items": [],
  "total": 0,
  "limit": 50,
  "offset": 0
}
```

- **`limit`**: `Query(default=50, ge=1, le=100)`
- **`offset`**: `Query(default=0, ge=0)`
- **`total`**: Total matching records (`SELECT count(*)`) independent of `limit`/`offset`.

## Deterministic Ordering

- **`users`**, **`vehicles`**, **`vendors`**, **`parts`**, **`audit-logs`**: `(created_at DESC, id DESC)` — deterministic tie-breaking even on equal timestamps.
- **`vehicle_registration_history`**: `(effective_from DESC, recorded_at DESC, id DESC)`.

## Server-Side Filter Normalization

Filter query parameters pass through the same normalization helpers ([app/core/normalization.py](../../app/core/normalization.py)) used during writes:
- `vehicle_code`, `vendor_code`, `part_sku`, `part_category`: trimmed uppercase via `normalize_code(...)`.
- `registration_no`: normalized via `normalize_registration_no(...)` (matches `vehicles.current_registration_normalized`).
- `vin_or_chassis_no`: normalized via `normalize_vin_or_chassis(...)` (matches `vehicles.vin_or_chassis_normalized`).
- `make`, `model`: case-insensitive exact match (`func.lower(...)`) after `clean_nonblank_text(...)`.
- Malformed filter inputs (blank whitespace, control characters, non-ASCII/disallowed symbols) raise `ValueError` → `HTTP 422` cleanly.

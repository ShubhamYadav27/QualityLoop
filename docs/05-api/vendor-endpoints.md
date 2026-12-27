# Vendor Endpoints (`/api/v1/vendors`)

Verified in [app/api/v1/vendors.py](../../app/api/v1/vendors.py), [app/schemas/vendors.py](../../app/schemas/vendors.py), and [app/services/vendor_service.py](../../app/services/vendor_service.py).

---

## `POST /api/v1/vendors`
- **Role**: `ADMIN` or `ANALYST`.
- **Request (`VendorCreateRequest`, `extra="forbid"`)**:
  - `vendor_code`: `str` (`1..40`, normalized `strip().upper()`)
  - `name`: `str` (`1..200`, trimmed non-blank)
  - `status`: `"ACTIVE" | "INACTIVE"` (default `"ACTIVE"`)
  - `reason`: `str | None` (`<= 500`)
- **Response (`201 Created`, `VendorResponse`)**: `id`, `vendor_code`, `name`, `status`, `created_at`.
- **Errors**: `403`, `409` (`uq_vendors_vendor_code`, `40P01`), `422`.
- **Audit**: `VENDOR_CREATED` (`entity_type="vendor"`).

## `GET /api/v1/vendors` & `GET /api/v1/vendors/{vendor_id}`
- **Role**: Any active authenticated user (`get_current_user`).
- **List Filters**: `status` (`ACTIVE | INACTIVE`), `vendor_code` (normalized `422` if blank/control chars), `limit` (`1..100`), `offset` (`>= 0`).
- **Response**: `VendorListResponse` (`200 OK`) / `VendorResponse` (`200 OK`, `404` if missing).

## `PATCH /api/v1/vendors/{vendor_id}`
- **Role**: `ADMIN` or `ANALYST`.
- **Purpose**: Update mutable `name` and/or `status` under `vendors FOR UPDATE` (`vendor_code` is immutable — sending it returns `422` via `extra="forbid"`).
- **Request (`VendorUpdateRequest`, `extra="forbid"`)**: `name | None`, `status | None` (at least one required), mandatory non-blank `reason` (`1..500`).
- **No-op Behavior**: Unchanged state rolls back cleanly without writing an audit row (`TESTED`).
- **Audit**: `VENDOR_UPDATED` with `before_state` and `after_state`.

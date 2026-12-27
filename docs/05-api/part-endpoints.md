# Part Catalog Endpoints (`/api/v1/parts`)

Verified in [app/api/v1/parts.py](../../app/api/v1/parts.py), [app/schemas/parts.py](../../app/schemas/parts.py), and [app/services/part_service.py](../../app/services/part_service.py).

---

## `POST /api/v1/parts`
- **Role**: `ADMIN` or `ANALYST`.
- **Request (`PartCreateRequest`, `extra="forbid"`)**:
  - `part_sku`: `str` (`1..64`, normalized `strip().upper()`)
  - `name`: `str` (`1..200`, trimmed non-blank)
  - `part_category`: `str` (`1..64`, normalized `strip().upper()`)
  - `compatible_makes_models`: `list[{"make": str, "model": str}] | None` (`extra="forbid"` on entries)
  - `reason`: `str | None` (`<= 500`)
- **Note**: Canonical `parts` entries do **not** accept `vendor_id` (passing `vendor_id` is rejected `422`; supplier linkage lives on `refurb_parts` installations).
- **Response (`201 Created`, `PartResponse`)**: `id`, `part_sku`, `name`, `part_category`, `compatible_makes_models`, `created_at`.
- **Errors**: `403`, `409` (`uq_parts_part_sku`, `40P01`), `422`.
- **Audit**: `PART_CREATED` (`entity_type="part"`).

## `GET /api/v1/parts` & `GET /api/v1/parts/{part_id}`
- **Role**: Any active authenticated user (`get_current_user`).
- **List Filters**: `part_category`, `part_sku` (normalized; invalid input returns `422`), `limit` (`1..100`), `offset` (`>= 0`).
- **Response**: `PartListResponse` (`200 OK`) / `PartResponse` (`200 OK`, `404` if missing).

## `PATCH /api/v1/parts/{part_id}`
- **Role**: `ADMIN` or `ANALYST`.
- **Purpose**: Update mutable `name` and/or `compatible_makes_models` (`part_sku` and `part_category` are immutable — rejected `422` via `extra="forbid"`).
- **Clearing Compatibility**: Explicitly sending `"compatible_makes_models": null` is tracked via `model_fields_set` and clears compatibility metadata to `NULL` (`TESTED` in `test_vehicles_vendors_parts.py`).
- **No-op Behavior**: Unchanged state rolls back with zero audit row (`TESTED`).
- **Audit**: `PART_UPDATED` with `before_state` and `after_state`.

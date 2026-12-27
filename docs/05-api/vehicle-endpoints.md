# Vehicle & Registration Endpoints (`/api/v1/vehicles`)

Verified in [app/api/v1/vehicles.py](../../app/api/v1/vehicles.py), [app/schemas/vehicles.py](../../app/schemas/vehicles.py), and [app/services/vehicle_service.py](../../app/services/vehicle_service.py).

---

## `POST /api/v1/vehicles`
- **Role**: `ADMIN` or `ANALYST` (`SOURCE_CORRECTION_ROLES`).
- **Purpose**: Create a vehicle master record **without** an initial registration (`current_registration_* = null`; plates must be assigned via `/registrations`) (`IMPLEMENTED` / `TESTED`).
- **Request (`VehicleCreateRequest`, `extra="forbid"`)**:
  - `vehicle_code`: `str` (`1..40`, normalized `strip().upper()`, control chars rejected)
  - `vin_or_chassis_no`: `str | None` (`<= 64`; normalized to uppercase ASCII alnum excluding spaces/hyphens without forcing 17-char length)
  - `make`, `model`: `str | None` (`<= 64`, trimmed non-blank)
  - `model_year`: `int | None` (`1980..2100`, DB CHECK `>= 1980`)
  - `reason`: `str | None` (`<= 500`)
- **Response (`201 Created`, `VehicleResponse`)**: includes `vin_or_chassis_normalized` and `current_registration_normalized`.
- **Errors**: `403` (role/TOCTOU), `409` (`uq_vehicles_vehicle_code`, `ix_vehicles_vin_normalized_unique`, `40P01`), `422`.
- **Audit**: `VEHICLE_CREATED` (`entity_type="vehicle"`).

## `GET /api/v1/vehicles` & `GET /api/v1/vehicles/{vehicle_id}`
- **Role**: Any active authenticated user (`get_current_user`).
- **List Filters**: `vehicle_code`, `registration_no`, `vin_or_chassis_no`, `make`, `model` (identifiers normalized identically to writes; invalid filter format returns `422`), `limit` (`1..100`), `offset` (`>= 0`).
- **Response**: `VehicleListResponse` (`200 OK`) / `VehicleResponse` (`200 OK`, `404` if missing).

---

## `POST /api/v1/vehicles/{vehicle_id}/registrations`
- **Role**: `ADMIN` or `ANALYST`.
- **Purpose**: Atomically assign initial plate or close current active registration (`effective_to = effective_ts`) and insert new active plate (`effective_from = GREATEST(clock_timestamp(), prev + 1us)`), updating `vehicles.current_registration_*` in the same transaction (`IMPLEMENTED` / `TESTED`).
- **Request (`VehicleRegistrationCreateRequest`, `extra="forbid"`)**:
  - `registration_no`: `str` (`1..32`, ASCII letters/digits/spaces/hyphens → trimmed display + normalized uppercase alnum)
  - `reason`: `str` (`1..500`, mandatory non-blank)
- **Response (`201 Created`, `VehicleRegistrationHistoryResponse`)**.
- **Errors**: `403` (role/TOCTOU), `404` (vehicle missing), `409` (same plate already active on same vehicle, active plate conflict on another vehicle via `ix_veh_reg_hist_unique_active_plate` / `ix_vehicles_curr_reg_normalized_unique`, or `40P01` deadlock), `422`.
- **Audit**: `VEHICLE_REGISTRATION_ASSIGNED` or `VEHICLE_REGISTRATION_REPLACED` (`entity_type="vehicle_registration"`).

## `GET /api/v1/vehicles/{vehicle_id}/registrations`
- **Role**: Any active authenticated user (`get_current_user`).
- **Purpose**: Return paginated registration timeline for `vehicle_id` ordered by `(effective_from DESC, recorded_at DESC, id DESC)` (`200 OK` or `404` if vehicle does not exist).

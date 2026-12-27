# API Overview (`/api/v1`)

Cross-checked directly against `create_app().openapi()` ([app/main.py](../../app/main.py), [app/api/v1/\_\_init\_\_.py](../../app/api/v1/__init__.py)).

## Implemented Endpoints (`22` HTTP Operations Across `14` OpenAPI Paths)

| Group | Method | Exact Path | Auth / Allowed Roles | Status |
| --- | --- | --- | --- | --- |
| **Health** | `GET` | `/api/v1/health/live` | Public | `IMPLEMENTED` / `TESTED` |
| **Health** | `GET` | `/api/v1/health/ready` | Public | `IMPLEMENTED` / `TESTED` |
| **Auth** | `POST` | `/api/v1/auth/login` | Public (identifier + Argon2id password) | `IMPLEMENTED` / `TESTED` |
| **Auth** | `GET` | `/api/v1/auth/me` | Active Bearer (`ADMIN`, `ANALYST`, `QC_REVIEWER`, `READ_ONLY`) | `IMPLEMENTED` / `TESTED` |
| **Users** | `POST` | `/api/v1/users` | `ADMIN` | `IMPLEMENTED` / `TESTED` |
| **Users** | `GET` | `/api/v1/users` | `ADMIN` | `IMPLEMENTED` / `TESTED` |
| **Users** | `GET` | `/api/v1/users/{user_id}` | `ADMIN` | `IMPLEMENTED` / `TESTED` |
| **Users** | `PATCH` | `/api/v1/users/{user_id}` | `ADMIN` | `IMPLEMENTED` / `TESTED` |
| **Audit** | `GET` | `/api/v1/audit-logs` | `ADMIN`, `ANALYST`, `QC_REVIEWER` | `IMPLEMENTED` / `TESTED` |
| **Vehicles** | `POST` | `/api/v1/vehicles` | `ADMIN`, `ANALYST` | `IMPLEMENTED` / `TESTED` |
| **Vehicles** | `GET` | `/api/v1/vehicles` | Any Active User | `IMPLEMENTED` / `TESTED` |
| **Vehicles** | `GET` | `/api/v1/vehicles/{vehicle_id}` | Any Active User | `IMPLEMENTED` / `TESTED` |
| **Registrations** | `POST` | `/api/v1/vehicles/{vehicle_id}/registrations` | `ADMIN`, `ANALYST` | `IMPLEMENTED` / `TESTED` |
| **Registrations** | `GET` | `/api/v1/vehicles/{vehicle_id}/registrations` | Any Active User | `IMPLEMENTED` / `TESTED` |
| **Vendors** | `POST` | `/api/v1/vendors` | `ADMIN`, `ANALYST` | `IMPLEMENTED` / `TESTED` |
| **Vendors** | `GET` | `/api/v1/vendors` | Any Active User | `IMPLEMENTED` / `TESTED` |
| **Vendors** | `GET` | `/api/v1/vendors/{vendor_id}` | Any Active User | `IMPLEMENTED` / `TESTED` |
| **Vendors** | `PATCH` | `/api/v1/vendors/{vendor_id}` | `ADMIN`, `ANALYST` | `IMPLEMENTED` / `TESTED` |
| **Parts** | `POST` | `/api/v1/parts` | `ADMIN`, `ANALYST` | `IMPLEMENTED` / `TESTED` |
| **Parts** | `GET` | `/api/v1/parts` | Any Active User | `IMPLEMENTED` / `TESTED` |
| **Parts** | `GET` | `/api/v1/parts/{part_id}` | Any Active User | `IMPLEMENTED` / `TESTED` |
| **Parts** | `PATCH` | `/api/v1/parts/{part_id}` | `ADMIN`, `ANALYST` | `IMPLEMENTED` / `TESTED` |

*(Total: `14` OpenAPI paths, `22` HTTP operations across `health`, `auth`, `users`, `audit-logs`, `vehicles`, `registrations`, `vendors`, and `parts`.)*

## Planned Domains — `NOT IMPLEMENTED`

| Domain | Planned Milestone | Current Status |
| --- | --- | --- |
| Refurbishment jobs & installed/removed parts (`/refurbishments*`, `/refurb-parts*`) | M4 Phase A | `NOT IMPLEMENTED` |
| Warranty claims, service events, claim evidence & traceability views | M4 Phase B | `NOT IMPLEMENTED` |
| Attribution assessments & candidate links | M5 | `NOT IMPLEMENTED` |
| Financial cost exposure (`cost_entries`) | M6 | `NOT IMPLEMENTED` |
| Repeat-failure clustering & snapshots | M7 | `NOT IMPLEMENTED` |
| Preventive QC rules, versions & human approval endpoints | M8 | `NOT IMPLEMENTED` |

# M3 — Database Integrity Hardening & Master Domain APIs

**Status:** `IMPLEMENTED` / `TESTED` | **Commits:** `8a606a6` (Migration `0004`), `d7f655f` (Application Layer)

## Part A — Migration `0004_m3_integrity_hardening` (`8a606a6`)
- Added `ck_refurb_parts_removal_consistency` (`removed_at IS NULL <-> removal_reason IS NULL` and non-blank `removal_reason` when removed).
- Hardened `public.correct_refurb_part` to enforce non-blank removal reasons and clean NULL clearing.
- Attached `trg_vehicle_registration_history_guard_insert` (blocking pre-closed inserts by non-`vutto_migrator` roles) and `trg_vehicle_registration_history_guard_update` (blocking all edits to closed rows and permitting only active→closed transitions without altering immutable columns).

## Part B — Vehicle, Registration, Vendor & Part APIs (`d7f655f`)
- **Normalization Helper Module**: [app/core/normalization.py](../../app/core/normalization.py).
- **Vehicle & Registration Lifecycle**: `POST/GET /api/v1/vehicles`, `GET /api/v1/vehicles/{vehicle_id}`, `POST/GET /api/v1/vehicles/{vehicle_id}/registrations` under `users FOR SHARE` → `vehicles FOR UPDATE` lock ordering, monotonic PostgreSQL `clock_timestamp()` closure, active-plate conflict mapping (`23505` → `409`), and `40P01` deadlock mapping.
- **Vendor & Part Master APIs**: `POST/GET/PATCH /api/v1/vendors*` and `/api/v1/parts*`, immutable `vendor_code`/`part_sku`/`part_category` enforcement (`extra="forbid"`), strict `CompatibleMakeModelSchema` JSONB validation, and no-op PATCH rollback hygiene.

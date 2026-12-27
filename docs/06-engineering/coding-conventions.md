# Coding Conventions

Grounded in [pyproject.toml](../../pyproject.toml) and `app/`.

## Python, Typing & Formatting (`IMPLEMENTED`)

- **Target Python**: `>=3.12,<3.13` (`from __future__ import annotations` used across M2/M3 services and schemas).
- **Ruff Rules**: `line-length = 100`, `select = ["E", "F", "I", "N", "W", "UP", "B", "SIM"]`; `migrations/versions/*.py` ignores `E501` for readable embedded SQL blocks.
- **Mypy Strictness**: `strict = true`, `disallow_untyped_defs = true`, `warn_unused_configs = true`, `plugins = ["pydantic.mypy"]`.

## Application Layer Patterns

- **Routers (`app/api/v1/*.py`)**: Thin HTTP boundary; inject `Session = Depends(get_db)` and `User = Depends(get_current_user | require_roles(...))`; translate typed domain exceptions into HTTP status codes (`403`, `404`, `409`, `422`).
- **Schemas (`app/schemas/*.py`)**: All write request models enforce `ConfigDict(extra="forbid")`; response models use `ConfigDict(from_attributes=True)`; PATCH schemas verify at least one mutable field was provided (use `model_fields_set` when distinguishing omitted vs explicit `null`, as in `PartUpdateRequest`).
- **Services (`app/services/*_service.py`)**: Explicit static methods, direct synchronous SQLAlchemy 2.x queries (no separate repository layer), `lock_and_verify_write_actor()` first on writes, `AuditService.record_event()` flushed in the same transaction, `db.commit()` on success, `db.rollback()` on any error or no-op.
- **Normalization ([app/core/normalization.py](../../app/core/normalization.py))**: Server-side canonical formatting for plates (`parse_registration_no`), VIN/chassis (`parse_vin_or_chassis`), codes/SKUs/categories (`normalize_code`), and display text (`clean_nonblank_text`).

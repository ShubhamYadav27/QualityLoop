# Engineering Quality Gates

Every milestone or pull request on `main` must pass all five gates before acceptance:

| Gate | Windows PowerShell Command | Expected Outcome |
| --- | --- | --- |
| **1. Test Suite** | `.\.venv\Scripts\pytest.exe -v` | Zero failures, zero unexpected skips, real PG16 `*_test` DB |
| **2. Lint** | `.\.venv\Scripts\ruff.exe check .` | `All checks passed!` (`0` errors) |
| **3. Type Check** | `.\.venv\Scripts\mypy.exe app tests` | `Success: no issues found` (`strict = true`) |
| **4. Alembic Head** | `.\.venv\Scripts\alembic.exe current; .\.venv\Scripts\alembic.exe heads` | Single head, live dev & test DBs aligned |
| **5. Git Diff Hygiene** | `git status --short; git diff --check` | Zero unintended files, secrets, or whitespace errors |

## Formatting Verification
- Scope formatting checks (`ruff format --check <changed-files>`) to files modified by the current milestone rather than reformatting unrelated legacy modules.
- Note: [pyproject.toml](../../pyproject.toml) exempts `migrations/versions/*.py` from `E501` line-length lint checks so embedded PostgreSQL DDL/PL/pgSQL remains clean and readable.

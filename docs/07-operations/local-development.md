# Local Development Guide (Windows PowerShell 5.1)

Verified on Windows (`C:\Vutto QualityLoop`) using PowerShell 5.1 syntax (`;` separator rather than `&&`).

## Prerequisites
- Python `3.12.x` (`pyproject.toml`: `requires-python = ">=3.12,<3.13"`)
- `uv` (for virtual environment creation & editable install)
- Docker Desktop + Docker Compose (`docker-compose`)

## Step-by-Step Setup

1. **Create virtual environment & install dependencies**:
   ```powershell
   uv venv .venv --python 3.12
   .\.venv\Scripts\Activate.ps1
   uv pip install -e ".[dev]"
   ```
2. **Create `.env` from template** (and replace all placeholder passwords + 32+ char `JWT_SECRET_KEY`):
   ```powershell
   Copy-Item .env.example .env
   ```
3. **Start PostgreSQL 16**:
   ```powershell
   docker-compose up -d --wait
   docker-compose ps
   ```
4. **Apply database migrations**:
   ```powershell
   .\.venv\Scripts\alembic.exe upgrade head
   .\.venv\Scripts\alembic.exe current
   ```
5. **Bootstrap initial local `ADMIN` account** (only if no `ADMIN` exists):
   ```powershell
   $env:VUTTO_BOOTSTRAP_ADMIN_PASSWORD = "<strong-password>"
   .\.venv\Scripts\python.exe -m app.cli bootstrap-admin --username local_admin --email local_admin@example.test
   Remove-Item Env:VUTTO_BOOTSTRAP_ADMIN_PASSWORD
   ```
6. **Start FastAPI locally**:
   ```powershell
   .\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --reload
   ```
   Verify liveness & readiness:
   ```powershell
   Invoke-RestMethod http://127.0.0.1:8000/api/v1/health/live
   Invoke-RestMethod http://127.0.0.1:8000/api/v1/health/ready
   ```
   Interactive OpenAPI docs are available at `http://127.0.0.1:8000/docs` while `APP_ENV != "production"`.
7. **Run checks & check Git**:
   ```powershell
   .\.venv\Scripts\pytest.exe -v
   .\.venv\Scripts\ruff.exe check .
   .\.venv\Scripts\mypy.exe app tests
   git status --short
   ```

"""FastAPI application entry point."""

from fastapi import FastAPI

from app.api.v1 import api_v1_router
from app.core.config import get_settings
from app.db.models_registry import import_all_models


def create_app() -> FastAPI:
    """Construct the Vutto QualityLoop FastAPI application."""
    import_all_models()
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        docs_url="/docs" if settings.app_env != "production" else None,
        redoc_url="/redoc" if settings.app_env != "production" else None,
    )
    app.include_router(api_v1_router)
    return app


app = create_app()

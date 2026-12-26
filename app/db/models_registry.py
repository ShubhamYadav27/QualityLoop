"""Central explicit import registry ensuring all 21 ORM models populate Base.metadata."""


def import_all_models() -> None:
    """Import every ORM module so SQLAlchemy metadata and Alembic see all 21 tables."""
    from app.models import (  # noqa: F401
        attribution,
        audit,
        auth,
        finance,
        intelligence,
        parts_vendors,
        qc,
        refurbishment,
        vehicles,
        warranty,
    )

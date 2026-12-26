"""Local-development-only initial administrator bootstrap CLI."""

from __future__ import annotations

import argparse
import getpass
import os
import sys

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.roles import UserRole
from app.db.models_registry import import_all_models
from app.db.session import get_session_factory
from app.models.auth import User
from app.schemas.users import UserCreateRequest
from app.services.user_service import UserService

BOOTSTRAP_PASSWORD_ENV = "VUTTO_BOOTSTRAP_ADMIN_PASSWORD"
_BOOTSTRAP_LOCK_K1 = 1448432724
_BOOTSTRAP_LOCK_K2 = 1


class BootstrapError(Exception):
    """Raised when initial administrator bootstrap preconditions are violated."""


def bootstrap_local_admin(
    db: Session,
    *,
    username: str,
    email: str,
    password: str,
    settings: Settings,
) -> User:
    """Create the initial ADMIN in local/test environments if no ADMIN exists yet."""
    if settings.app_env not in ("local", "test"):
        raise BootstrapError(
            "Local admin bootstrap is restricted to 'local' and 'test' environments."
        )

    # Serialize concurrent bootstrap invocations across processes via xact-scoped lock.
    db.execute(
        text("SELECT pg_advisory_xact_lock(:k1, :k2)"),
        {"k1": _BOOTSTRAP_LOCK_K1, "k2": _BOOTSTRAP_LOCK_K2},
    )

    existing_admin = db.execute(
        select(User.id).where(User.role == UserRole.ADMIN.value).limit(1)
    ).scalar_one_or_none()
    if existing_admin is not None:
        db.rollback()
        raise BootstrapError(
            "An administrator already exists; bootstrap refuses to overwrite or duplicate it."
        )

    payload = UserCreateRequest(
        username=username,
        email=email,
        password=password,
        role=UserRole.ADMIN,
        is_active=True,
        reason="Local development initial administrator bootstrap",
    )
    return UserService.create_user(
        db,
        payload=payload,
        actor=None,
        system_actor_role="SYSTEM_BOOTSTRAP",
    )


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Vutto QualityLoop local dev utilities.")
    sub = parser.add_subparsers(dest="command", required=True)
    boot = sub.add_parser(
        "bootstrap-admin",
        help="Create the first ADMIN user in local/test environments using explicit credentials.",
    )
    boot.add_argument(
        "--username",
        required=True,
        help="Initial admin username (normalized lowercase).",
    )
    boot.add_argument("--email", required=True, help="Initial admin email (normalized lowercase).")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for local initial-admin bootstrap."""
    args = _parse_args(argv)
    if args.command != "bootstrap-admin":
        return 2

    import_all_models()
    settings = get_settings()
    password = os.environ.get(BOOTSTRAP_PASSWORD_ENV, "")
    if not password:
        if sys.stdin.isatty():
            password = getpass.getpass("Initial admin password: ")
        else:
            print(
                f"ERROR: Set {BOOTSTRAP_PASSWORD_ENV} or run interactively.",
                file=sys.stderr,
            )
            return 1

    factory = get_session_factory()
    db = factory()
    try:
        user = bootstrap_local_admin(
            db,
            username=args.username,
            email=args.email,
            password=password,
            settings=settings,
        )
    except Exception as exc:
        print(f"Bootstrap failed: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()

    print(f"Bootstrapped initial ADMIN user_id={user.id} username={user.username}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

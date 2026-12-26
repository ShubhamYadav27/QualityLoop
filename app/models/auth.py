"""User authentication and RBAC model."""

from sqlalchemy import Boolean, CheckConstraint, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.roles import ALL_USER_ROLES
from app.db.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin

_ROLE_SQL = ", ".join(f"'{role}'" for role in ALL_USER_ROLES)


class User(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Application user principal with RBAC role."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(f"role IN ({_ROLE_SQL})", name="ck_users_role_valid"),
    )

    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(24), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

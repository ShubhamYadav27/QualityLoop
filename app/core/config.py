"""Application configuration loaded strictly from environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_PLACEHOLDER_MARKERS = ("replace_with_", "change_me", "changeme", "secret_placeholder")


def _validate_psycopg_url(value: SecretStr | None, field_name: str) -> SecretStr | None:
    if value is None:
        return None
    raw = value.get_secret_value().strip()
    if not raw.startswith("postgresql+psycopg://"):
        raise ValueError(
            f"{field_name} must use the synchronous 'postgresql+psycopg://' driver scheme."
        )
    return value


class Settings(BaseSettings):
    """Typed, secret-safe runtime configuration."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: Literal["local", "test", "staging", "production"] = "local"
    app_name: str = "Vutto QualityLoop"
    app_version: str = "0.1.0"
    debug: bool = False

    database_url: SecretStr
    migration_database_url: SecretStr | None = None
    test_database_url: SecretStr | None = None
    test_migration_database_url: SecretStr | None = None

    jwt_secret_key: SecretStr = Field(..., min_length=32)
    jwt_algorithm: Literal["HS256"] = "HS256"
    jwt_access_token_expire_minutes: int = Field(default=30, ge=5, le=1440)
    jwt_issuer: str = Field(default="vutto-qualityloop", min_length=1, max_length=128)
    jwt_audience: str = Field(default="vutto-qualityloop-api", min_length=1, max_length=128)

    @field_validator(
        "database_url",
        "migration_database_url",
        "test_database_url",
        "test_migration_database_url",
    )
    @classmethod
    def check_postgres_psycopg_urls(
        cls, value: SecretStr | None, info: object
    ) -> SecretStr | None:
        field_name = getattr(info, "field_name", "database_url")
        return _validate_psycopg_url(value, str(field_name))

    @field_validator("jwt_secret_key")
    @classmethod
    def check_jwt_secret_length(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value().strip()
        if len(raw) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters long.")
        return value

    @field_validator("jwt_issuer", "jwt_audience")
    @classmethod
    def check_non_blank_jwt_claims(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("JWT issuer and audience must not be blank.")
        return cleaned

    @model_validator(mode="after")
    def validate_non_test_secrets(self) -> "Settings":
        if self.app_env in ("staging", "production"):
            if self.debug:
                raise ValueError("DEBUG must be false in staging or production.")
            jwt_raw = self.jwt_secret_key.get_secret_value().lower()
            db_raw = self.database_url.get_secret_value().lower()
            for marker in _PLACEHOLDER_MARKERS:
                if marker in jwt_raw or marker in db_raw:
                    raise ValueError(
                        "Placeholder secrets are prohibited in staging or production."
                    )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()

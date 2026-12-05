"""Application settings loaded strictly from environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for BriefReady Studio API."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = Field(default="BriefReady Studio API")
    app_version: str = Field(default="0.1.0")
    app_env: Literal["development", "staging", "production", "test"] = Field(
        default="development"
    )
    debug: bool = Field(default=False)
    api_v1_prefix: str = Field(default="/api/v1")

    host: str = Field(default="127.0.0.1")
    port: int = Field(default=8000)

    cors_origins: str = Field(default="http://localhost:3000,http://127.0.0.1:3000")

    # CSRF/session signing key. Required in production; optional in development
    # so health checks keep working before authentication ships.
    security_secret_key: SecretStr | None = Field(default=None)
    session_ttl_hours: int = Field(default=24 * 7, ge=1, le=24 * 90)

    # Loaded solely from environment / .env; never hardcoded in source.
    database_url: str | None = Field(default=None)
    db_echo: bool = Field(default=False)
    db_pool_pre_ping: bool = Field(default=True)
    db_connect_timeout_seconds: int = Field(default=2, ge=1, le=30)

    @property
    def cors_origin_list(self) -> list[str]:
        """Return parsed list of non-empty CORS origins."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()

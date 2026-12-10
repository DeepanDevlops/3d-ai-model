"""API configuration from environment variables, validated at startup."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Development-only signing key. Production refuses to start with it (see _production_safe).
DEV_STORAGE_SIGNING_KEY = "dev-only-signing-key-change-me-0123456789abcdef"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="", env_file=None, extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    database_url: SecretStr = Field(
        description="libpq connection URL; secret because it can contain a password"
    )
    redis_url: SecretStr
    cors_allowed_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    dependency_timeout_seconds: float = Field(default=2.0, gt=0, le=10)
    # Used to build links in emails (verification, reset, invitation).
    web_base_url: str = "http://localhost:3000"
    # Development mail sink directory (git-ignored). See image2mesh_api.mail.
    mail_dir: Path = Path(".devmail")

    # Object storage (D-35). Local filesystem backend; directory is git-ignored.
    storage_dir: Path = Path(".storage")
    storage_signing_key: SecretStr = Field(
        default=SecretStr(DEV_STORAGE_SIGNING_KEY), description="HMAC key for signed URLs"
    )
    # Base URL that signed upload/download links point at (the API as the browser sees it).
    api_public_url: str = "http://localhost:8000"
    upload_url_ttl_seconds: int = Field(default=600, ge=30, le=3600)
    download_url_ttl_seconds: int = Field(default=300, ge=30, le=3600)

    # Image input limits (IN-01, D-36).
    upload_max_bytes: int = Field(default=20 * 1024 * 1024, gt=0, le=100 * 1024 * 1024)
    upload_max_pixels: int = Field(default=40_000_000, gt=0, le=200_000_000)
    upload_min_short_side: int = Field(default=256, ge=64)
    imaging_timeout_seconds: float = Field(default=30, gt=0, le=120)
    imaging_concurrency: int = Field(default=2, ge=1, le=8)
    imaging_memory_mb: int = Field(default=1536, ge=256)

    @model_validator(mode="after")
    def _production_safe(self) -> Settings:
        key = self.storage_signing_key.get_secret_value()
        if len(key) < 32:
            raise ValueError("STORAGE_SIGNING_KEY must be at least 32 characters")
        if self.app_env == "production" and key == DEV_STORAGE_SIGNING_KEY:
            raise ValueError("STORAGE_SIGNING_KEY must be set to a private value in production")
        return self

    @property
    def session_cookie_secure(self) -> bool:
        """Secure cookies everywhere except plain-http local development and tests."""
        return self.app_env == "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

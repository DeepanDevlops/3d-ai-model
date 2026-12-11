"""API configuration from environment variables, validated at startup."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from image2mesh_common.dev_credentials import (
    DEV_GEOMETRY_WORKER_TOKEN,
    DEV_INFERENCE_WORKER_TOKEN,
)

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

    # Jobs (Phase 4B, PRD §11). Initial values, to be tuned on real runs.
    inference_worker_token: SecretStr = Field(default=SecretStr(DEV_INFERENCE_WORKER_TOKEN))
    geometry_worker_token: SecretStr = Field(default=SecretStr(DEV_GEOMETRY_WORKER_TOKEN))
    job_lease_seconds: int = Field(default=60, ge=5, le=3600)
    job_max_attempts: int = Field(default=3, ge=1, le=10)
    job_retry_base_seconds: float = Field(default=10, ge=0, le=600)
    job_retry_max_seconds: float = Field(default=300, ge=0, le=3600)
    job_redispatch_after_seconds: int = Field(default=30, ge=1, le=3600)
    job_queue_max_age_seconds: int = Field(default=24 * 3600, ge=60)
    job_max_runtime_seconds: int = Field(default=2 * 3600, ge=60)
    jobs_max_active_per_workspace: int = Field(default=3, ge=1, le=100)
    job_artifact_max_bytes: int = Field(default=200 * 1024 * 1024, gt=0)

    @model_validator(mode="after")
    def _production_safe(self) -> Settings:
        key = self.storage_signing_key.get_secret_value()
        if len(key) < 32:
            raise ValueError("STORAGE_SIGNING_KEY must be at least 32 characters")
        if self.app_env == "production" and key == DEV_STORAGE_SIGNING_KEY:
            raise ValueError("STORAGE_SIGNING_KEY must be set to a private value in production")
        tokens = {
            "INFERENCE_WORKER_TOKEN": (self.inference_worker_token, DEV_INFERENCE_WORKER_TOKEN),
            "GEOMETRY_WORKER_TOKEN": (self.geometry_worker_token, DEV_GEOMETRY_WORKER_TOKEN),
        }
        for name, (value, dev) in tokens.items():
            if len(value.get_secret_value()) < 32:
                raise ValueError(f"{name} must be at least 32 characters")
            if self.app_env == "production" and value.get_secret_value() == dev:
                raise ValueError(f"{name} must be set to a private value in production")
        if (
            self.inference_worker_token.get_secret_value()
            == self.geometry_worker_token.get_secret_value()
        ):
            raise ValueError("each worker kind needs its own token")
        return self

    @property
    def session_cookie_secure(self) -> bool:
        """Secure cookies everywhere except plain-http local development and tests."""
        return self.app_env == "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

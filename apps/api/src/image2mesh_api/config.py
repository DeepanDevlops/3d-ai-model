"""API configuration from environment variables, validated at startup."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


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

    @property
    def session_cookie_secure(self) -> bool:
        """Secure cookies everywhere except plain-http local development and tests."""
        return self.app_env == "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

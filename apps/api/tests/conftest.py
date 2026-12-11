from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from redis import Redis

from image2mesh_api.config import Settings
from image2mesh_api.main import create_app
from image2mesh_contracts import WorkerHeartbeat, WorkerKind

from .apiclient import MemoryMailer


@dataclass
class FakeProbes:
    db_ok: bool = True
    redis_ok: bool = True
    alive: set[WorkerKind] = field(default_factory=set)
    workers: list[WorkerHeartbeat] = field(default_factory=list)

    def check_database(self) -> None:
        if not self.db_ok:
            raise ConnectionError("db down")

    def check_redis(self) -> None:
        if not self.redis_ok:
            raise ConnectionError("redis down")

    def worker_kinds_alive(self) -> set[WorkerKind]:
        return self.alive

    def inference_workers(self) -> list[WorkerHeartbeat]:
        if not self.redis_ok:
            raise ConnectionError("redis down")
        return self.workers


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "app_env": "test",
        "database_url": SecretStr("postgresql://unused"),
        "redis_url": SecretStr("redis://unused"),
        # Never write test uploads into the repository's .storage directory.
        "storage_dir": Path(tempfile.mkdtemp(prefix="i2m-storage-")),
    }
    values.update(overrides)
    if values["app_env"] == "production":
        # Production refuses the development signing key; tests use a throwaway one.
        values.setdefault(
            "storage_signing_key", SecretStr("test-production-signing-key-" + "x" * 20)
        )
        values.setdefault(
            "inference_worker_token", SecretStr("test-prod-inference-token-" + "x" * 20)
        )
        values.setdefault(
            "geometry_worker_token", SecretStr("test-prod-geometry-token-" + "x" * 20)
        )
    return Settings.model_validate(values)


@pytest.fixture
def probes() -> FakeProbes:
    return FakeProbes()


@pytest.fixture
def client(probes: FakeProbes) -> TestClient:
    app = create_app(make_settings(), probes, mailer=MemoryMailer(), rate_limiter=NoLimits())
    return TestClient(app, raise_server_exceptions=False)


class NoLimits:
    """Unit tests never reach a rate-limited endpoint; this keeps them free of Redis."""

    def hit(self, limit: object, subject: str) -> None:
        del limit, subject


# --------------------------------------------------------------------------- integration
# Integration fixtures need the compose PostgreSQL and Redis. DATABASE_URL points at the server;
# tests run in their own database (image2mesh_test), recreated and migrated once per session.

TEST_DATABASE = "image2mesh_test"


@pytest.fixture(scope="session")
def migrated_db_url() -> str:
    from .dbtools import recreate_database, upgrade  # noqa: PLC0415 - integration-only imports

    url = recreate_database(os.environ["DATABASE_URL"], TEST_DATABASE)
    upgrade(url)
    return url


@pytest.fixture
def clean_state(migrated_db_url: str) -> Iterator[str]:
    from image2mesh_api.models_registry import Base  # noqa: PLC0415

    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with psycopg.connect(migrated_db_url, autocommit=True) as conn:
        conn.execute(f"TRUNCATE {tables} CASCADE")
    redis = Redis.from_url(os.environ["REDIS_URL"])
    redis.flushdb()
    redis.close()
    yield migrated_db_url


@pytest.fixture
def mailer() -> MemoryMailer:
    return MemoryMailer()


@pytest.fixture
def app_overrides() -> dict[str, object]:
    """Override in a test module to change settings for the ``app`` fixture."""
    return {}


@pytest.fixture
def app(
    clean_state: str, mailer: MemoryMailer, tmp_path: Path, app_overrides: dict[str, object]
) -> Iterator[FastAPI]:
    settings = make_settings(
        database_url=SecretStr(clean_state),
        redis_url=SecretStr(os.environ["REDIS_URL"]),
        cors_allowed_origins=["http://localhost:3000"],
        storage_dir=tmp_path / "storage",
        **app_overrides,
    )
    application = create_app(settings, FakeProbes(), mailer=mailer)
    with TestClient(application):  # runs lifespan so the engine is disposed afterwards
        yield application

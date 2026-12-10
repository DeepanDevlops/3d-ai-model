from __future__ import annotations

from dataclasses import dataclass, field

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from image2mesh_api.config import Settings
from image2mesh_api.main import create_app
from image2mesh_contracts import WorkerKind


@dataclass
class FakeProbes:
    db_ok: bool = True
    redis_ok: bool = True
    alive: set[WorkerKind] = field(default_factory=set)

    def check_database(self) -> None:
        if not self.db_ok:
            raise ConnectionError("db down")

    def check_redis(self) -> None:
        if not self.redis_ok:
            raise ConnectionError("redis down")

    def worker_kinds_alive(self) -> set[WorkerKind]:
        return self.alive


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "app_env": "test",
        "database_url": SecretStr("postgresql://unused"),
        "redis_url": SecretStr("redis://unused"),
    }
    values.update(overrides)
    return Settings.model_validate(values)


@pytest.fixture
def probes() -> FakeProbes:
    return FakeProbes()


@pytest.fixture
def client(probes: FakeProbes) -> TestClient:
    return TestClient(create_app(make_settings(), probes), raise_server_exceptions=False)

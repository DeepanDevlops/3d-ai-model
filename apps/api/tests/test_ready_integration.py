"""Readiness against the real PostgreSQL and Redis from infra/docker/compose.yaml."""

import os

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from image2mesh_api.config import Settings
from image2mesh_api.main import create_app

from .conftest import make_settings

pytestmark = pytest.mark.integration


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "database_url": SecretStr(os.environ["DATABASE_URL"]),
        "redis_url": SecretStr(os.environ["REDIS_URL"]),
    }
    values.update(overrides)
    return make_settings(**values)


def test_ready_against_real_dependencies() -> None:
    r = TestClient(create_app(_settings())).get("/api/v1/health/ready")
    assert r.status_code == 200, r.text
    names = {c["name"]: c["status"] for c in r.json()["components"]}
    assert names["postgres"] == "ok"
    assert names["redis"] == "ok"


def test_ready_reports_down_for_unreachable_database() -> None:
    bad = _settings(
        database_url=SecretStr("postgresql://nobody:x@127.0.0.1:1/none"),
        dependency_timeout_seconds=1,
    )
    r = TestClient(create_app(bad)).get("/api/v1/health/ready")
    assert r.status_code == 503
    assert "nobody" not in r.text  # credentials never echoed

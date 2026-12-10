from fastapi.testclient import TestClient

from image2mesh_contracts import WorkerKind

from .conftest import FakeProbes


def test_live_needs_no_dependencies(client: TestClient, probes: FakeProbes) -> None:
    probes.db_ok = probes.redis_ok = False
    r = client.get("/api/v1/health/live")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_ready_ok_when_all_up(client: TestClient, probes: FakeProbes) -> None:
    probes.alive = {WorkerKind.INFERENCE, WorkerKind.GEOMETRY}
    r = client.get("/api/v1/health/ready")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert {c["name"] for c in body["components"]} == {
        "postgres",
        "redis",
        "worker:inference",
        "worker:geometry",
    }


def test_ready_degraded_not_down_without_workers(client: TestClient) -> None:
    r = client.get("/api/v1/health/ready")
    assert r.status_code == 200
    assert r.json()["status"] == "degraded"


def test_ready_503_when_database_down(client: TestClient, probes: FakeProbes) -> None:
    probes.db_ok = False
    r = client.get("/api/v1/health/ready")
    assert r.status_code == 503
    body = r.json()
    assert body["status"] == "down"
    pg = next(c for c in body["components"] if c["name"] == "postgres")
    assert pg == {"name": "postgres", "status": "down", "detail": "unreachable"}


def test_ready_503_when_redis_down_and_skips_worker_read(
    client: TestClient, probes: FakeProbes
) -> None:
    probes.redis_ok = False
    r = client.get("/api/v1/health/ready")
    assert r.status_code == 503
    assert all(not c["name"].startswith("worker:") for c in r.json()["components"])

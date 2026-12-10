from fastapi import FastAPI
from fastapi.testclient import TestClient

from image2mesh_api.main import create_app

from .apiclient import MemoryMailer
from .conftest import FakeProbes, NoLimits, make_settings


def test_unknown_route_uses_error_envelope(client: TestClient) -> None:
    r = client.get("/api/v1/nope")
    assert r.status_code == 404
    err = r.json()["error"]
    assert err["code"] == "NOT_FOUND"
    assert err["request_id"] == r.headers["X-Request-ID"]


def test_unhandled_exception_hides_internals() -> None:
    app: FastAPI = create_app(
        make_settings(), FakeProbes(), mailer=MemoryMailer(), rate_limiter=NoLimits()
    )

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("secret-internal-detail")

    r = TestClient(app, raise_server_exceptions=False).get("/boom")
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "secret-internal-detail" not in r.text
    assert "Traceback" not in r.text


def test_safe_request_id_is_propagated(client: TestClient) -> None:
    r = client.get("/api/v1/health/live", headers={"X-Request-ID": "abc-12345678"})
    assert r.headers["X-Request-ID"] == "abc-12345678"


def test_unsafe_request_id_is_replaced(client: TestClient) -> None:
    r = client.get("/api/v1/health/live", headers={"X-Request-ID": "bad\nid injected"})
    assert r.headers["X-Request-ID"] != "bad\nid injected"
    assert len(r.headers["X-Request-ID"]) == 32


def test_docs_disabled_in_production() -> None:
    # A real mailer is passed in: without one the API refuses to start in production.
    app = create_app(
        make_settings(app_env="production"),
        FakeProbes(),
        mailer=MemoryMailer(),
        rate_limiter=NoLimits(),
    )
    c = TestClient(app)
    assert c.get("/api/docs").status_code == 404
    assert c.get("/api/openapi.json").status_code == 404

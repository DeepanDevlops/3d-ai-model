"""Application factory. Run with:

uvicorn image2mesh_api.main:create_app --factory --port 8000
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from image2mesh_api import __version__, health
from image2mesh_api.config import Settings, get_settings
from image2mesh_api.errors import install_error_handlers
from image2mesh_api.health import DependencyProbes, LiveProbes
from image2mesh_api.middleware import request_context
from image2mesh_common.logging import configure_logging


def create_app(settings: Settings | None = None, probes: DependencyProbes | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging("api", settings.log_level)
    app = FastAPI(
        title="Image2Mesh AI API",
        version=__version__,
        # Interactive docs only outside production.
        docs_url=None if settings.app_env == "production" else "/api/docs",
        redoc_url=None,
        openapi_url=None if settings.app_env == "production" else "/api/openapi.json",
    )
    app.state.settings = settings
    app.state.probes = probes or LiveProbes(settings)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "Idempotency-Key", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )
    app.middleware("http")(request_context)
    install_error_handlers(app)
    app.include_router(health.router)
    return app

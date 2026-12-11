"""Application factory. Run with:

uvicorn image2mesh_api.main:create_app --factory --port 8000
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from redis import Redis
from sqlalchemy.orm import sessionmaker

from image2mesh_api import __version__, health
from image2mesh_api.config import Settings, get_settings
from image2mesh_api.csrf import make_origin_guard
from image2mesh_api.db import make_engine
from image2mesh_api.errors import install_error_handlers
from image2mesh_api.health import DependencyProbes, LiveProbes
from image2mesh_api.mail import Mailer, build_mailer
from image2mesh_api.middleware import request_context
from image2mesh_api.modules.assets.router import router as storage_router
from image2mesh_api.modules.engine_registry.router import router as admin_engines_router
from image2mesh_api.modules.identity.router import router as auth_router
from image2mesh_api.modules.input_qa.preflight import Preflight, SandboxConfig
from image2mesh_api.modules.input_qa.router import router as inputs_router
from image2mesh_api.modules.jobs.dispatch import Dispatcher, RedisDispatcher
from image2mesh_api.modules.jobs.router import admin_router as jobs_admin_router
from image2mesh_api.modules.jobs.router import internal_router as jobs_internal_router
from image2mesh_api.modules.jobs.router import router as jobs_router
from image2mesh_api.modules.projects.router import router as projects_router
from image2mesh_api.modules.routing.router import router as routing_router
from image2mesh_api.modules.workspaces.router import invitations_router
from image2mesh_api.modules.workspaces.router import router as workspaces_router
from image2mesh_api.ratelimit import RateLimiter, RedisRateLimiter
from image2mesh_api.storage import LocalObjectStore, Signer
from image2mesh_common.logging import configure_logging


def create_app(
    settings: Settings | None = None,
    probes: DependencyProbes | None = None,
    *,
    mailer: Mailer | None = None,
    rate_limiter: RateLimiter | None = None,
    dispatcher: Dispatcher | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging("api", settings.log_level)
    mailer = mailer or build_mailer(settings)  # refuses the dev mail sink in production
    engine = make_engine(
        settings.database_url.get_secret_value(),
        connect_timeout=max(1, int(settings.dependency_timeout_seconds)),
    )
    redis_client: Redis | None = None
    if rate_limiter is None or dispatcher is None:
        redis_client = Redis.from_url(
            settings.redis_url.get_secret_value(),
            socket_timeout=settings.dependency_timeout_seconds,
            socket_connect_timeout=settings.dependency_timeout_seconds,
        )
        if rate_limiter is None:
            rate_limiter = RedisRateLimiter(redis_client)
        if dispatcher is None:
            dispatcher = RedisDispatcher(redis_client)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        engine.dispose()
        if redis_client is not None:
            redis_client.close()

    app = FastAPI(
        title="Image2Mesh AI API",
        version=__version__,
        # Interactive docs only outside production.
        docs_url=None if settings.app_env == "production" else "/api/docs",
        redoc_url=None,
        openapi_url=None if settings.app_env == "production" else "/api/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.probes = probes or LiveProbes(settings)
    app.state.mailer = mailer
    app.state.rate_limiter = rate_limiter
    app.state.dispatcher = dispatcher
    app.state.session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    app.state.object_store = LocalObjectStore(settings.storage_dir)
    app.state.signer = Signer(settings.storage_signing_key.get_secret_value().encode())
    app.state.preflight = Preflight(
        SandboxConfig(
            max_bytes=settings.upload_max_bytes,
            max_pixels=settings.upload_max_pixels,
            min_short_side=settings.upload_min_short_side,
            timeout_seconds=settings.imaging_timeout_seconds,
            memory_mb=settings.imaging_memory_mb,
        ),
        settings.imaging_concurrency,
    )

    # Middleware: the last one added runs first. Order on the way in:
    # request id -> CORS -> cross-site origin guard -> routes.
    app.middleware("http")(make_origin_guard(settings.cors_allowed_origins))
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "Idempotency-Key", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )
    app.middleware("http")(request_context)
    install_error_handlers(app)
    app.include_router(health.router)
    app.include_router(auth_router)
    app.include_router(workspaces_router)
    app.include_router(invitations_router)
    app.include_router(projects_router)
    app.include_router(inputs_router)
    app.include_router(storage_router)
    app.include_router(routing_router)
    app.include_router(admin_engines_router)
    app.include_router(jobs_router)
    app.include_router(jobs_internal_router)
    app.include_router(jobs_admin_router)
    return app

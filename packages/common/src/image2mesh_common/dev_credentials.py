"""Development-only worker credentials for the internal jobs API (D-49).

Shared so a fresh checkout works without editing .env. The API and both workers refuse
these values when APP_ENV=production.
"""

from __future__ import annotations

DEV_INFERENCE_WORKER_TOKEN = "dev-only-inference-worker-token-0123456789abcdef"  # noqa: S105 - dev-only, refused in production
DEV_GEOMETRY_WORKER_TOKEN = "dev-only-geometry-worker-token-0123456789abcdef"  # noqa: S105 - dev-only, refused in production
DEV_TOKENS = frozenset({DEV_INFERENCE_WORKER_TOKEN, DEV_GEOMETRY_WORKER_TOKEN})


def check_worker_token(app_env: str, token: str) -> None:
    if len(token) < 32:
        msg = "worker token must be at least 32 characters"
        raise ValueError(msg)
    if app_env == "production" and token in DEV_TOKENS:
        msg = "the development worker token cannot be used in production"
        raise ValueError(msg)

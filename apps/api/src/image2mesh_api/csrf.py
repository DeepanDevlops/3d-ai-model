"""Cross-site request forgery defence for cookie-authenticated requests.

Layer 1: the session cookie is ``SameSite=Lax`` (browsers do not attach it to cross-site
POST/PATCH/DELETE).
Layer 2 (this middleware): for unsafe methods, a browser-supplied ``Origin`` must be one of
the configured origins, and ``Sec-Fetch-Site: cross-site`` is refused. Requests with neither
header (curl, server-side calls from the Next.js app) are allowed; they cannot carry a
victim's cookie without the victim's browser, which always sends these headers.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from fastapi import Request, Response

from image2mesh_api.errors import error_response

logger = logging.getLogger(__name__)

UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def origin_allowed(
    method: str, origin: str | None, fetch_site: str | None, allowed: set[str]
) -> bool:
    if method.upper() not in UNSAFE_METHODS:
        return True
    if origin is not None:
        return origin.rstrip("/") in allowed
    return fetch_site != "cross-site"


def make_origin_guard(
    allowed_origins: list[str],
) -> Callable[[Request, Callable[[Request], Awaitable[Response]]], Awaitable[Response]]:
    allowed = {o.rstrip("/") for o in allowed_origins}

    async def origin_guard(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if not origin_allowed(
            request.method,
            request.headers.get("origin"),
            request.headers.get("sec-fetch-site"),
            allowed,
        ):
            logger.warning(
                "cross-site request refused", extra={"context": {"path": request.url.path}}
            )
            return error_response(
                request, 403, "CSRF_ORIGIN_REJECTED", "Cross-site request refused."
            )
        return await call_next(request)

    return origin_guard

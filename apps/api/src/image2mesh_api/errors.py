"""Uniform error responses (SEC-10): stable code + user-safe message + request id.

Unexpected exceptions are logged with full diagnostics but the client only sees
INTERNAL_ERROR. Stack traces never leave the server.
"""

from __future__ import annotations

import logging
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from image2mesh_contracts import ErrorBody, ErrorEnvelope

logger = logging.getLogger(__name__)

_STATUS_CODES: dict[int, str] = {
    400: "BAD_REQUEST",
    401: "UNAUTHENTICATED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    413: "PAYLOAD_TOO_LARGE",
    422: "VALIDATION_ERROR",
    429: "RATE_LIMITED",
    503: "SERVICE_UNAVAILABLE",
}


class AppError(Exception):
    """A domain error with a stable code and a user-safe message.

    Raise it from services; the handler turns it into the error envelope. Never put
    internal details (SQL, ids of other tenants, stack traces) in ``message``.
    """

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        *,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message
        self.headers = headers or {}


def not_found() -> AppError:
    """The single response for "does not exist" and "exists but is not yours" (SEC-01)."""
    return AppError(404, "NOT_FOUND", "Not Found")


def _request_id(request: Request) -> str | None:
    value = getattr(request.state, "request_id", None)
    return value if isinstance(value, str) else None


def error_response(request: Request, status: int, code: str, message: str) -> JSONResponse:
    body = ErrorEnvelope(
        error=ErrorBody(code=code, message=message, request_id=_request_id(request))
    )
    return JSONResponse(status_code=status, content=body.model_dump())


async def _app_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, AppError):
        return await _unhandled_exception(request, exc)
    response = error_response(request, exc.status, exc.code, exc.message)
    response.headers.update(exc.headers)
    return response


async def _http_exception(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, StarletteHTTPException):
        return await _unhandled_exception(request, exc)
    code = _STATUS_CODES.get(exc.status_code, "HTTP_ERROR")
    message = HTTPStatus(exc.status_code).phrase
    return error_response(request, exc.status_code, code, message)


async def _validation_exception(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):
        return await _unhandled_exception(request, exc)
    fields = sorted({".".join(str(p) for p in err.get("loc", ())) for err in exc.errors()})
    return error_response(
        request, 422, "VALIDATION_ERROR", f"Invalid request fields: {', '.join(fields)}"
    )


async def _unhandled_exception(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled exception", extra={"context": {"request_id": _request_id(request)}})
    return error_response(request, 500, "INTERNAL_ERROR", "An unexpected error occurred.")


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(StarletteHTTPException, _http_exception)
    app.add_exception_handler(RequestValidationError, _validation_exception)
    app.add_exception_handler(Exception, _unhandled_exception)

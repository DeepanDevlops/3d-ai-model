"""/api/v1/auth endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Request, Response, status

from image2mesh_api.db import UowDep
from image2mesh_api.errors import AppError
from image2mesh_api.modules.identity import service
from image2mesh_api.modules.identity.deps import SESSION_COOKIE, CurrentUser
from image2mesh_api.modules.identity.schemas import (
    Accepted,
    Done,
    EmailRequest,
    LoginRequest,
    PasswordChange,
    PasswordResetConfirm,
    RegisterRequest,
    SessionOut,
    TokenRequest,
    UserOut,
)
from image2mesh_api.modules.workspaces import service as workspaces
from image2mesh_api.ratelimit import (
    EMAIL_SEND_PER_EMAIL,
    EMAIL_SEND_PER_IP,
    LOGIN_PER_EMAIL,
    LOGIN_PER_IP,
    REGISTER_PER_IP,
    TOKEN_USE_PER_IP,
    RateLimiter,
)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

PERSONAL_WORKSPACE_NAME = "Personal"


def _limiter(request: Request) -> RateLimiter:
    limiter: RateLimiter = request.app.state.rate_limiter
    return limiter


def _ip(request: Request) -> str:
    # Direct peer address. Proxy headers are not trusted until a proxy is deployed (Phase 11).
    return request.client.host if request.client else "unknown"


def _web(request: Request) -> str:
    url: str = request.app.state.settings.web_base_url
    return url


def _user_out(user_id: uuid.UUID, uow: UowDep) -> UserOut:
    user = service.get_user(uow.db, user_id)
    if user is None:
        raise AppError(401, "UNAUTHENTICATED", "Sign in to continue.")
    return UserOut(
        id=user.id,
        email=user.email,
        email_verified=user.email_verified_at is not None,
        created_at=user.created_at,
    )


@router.post("/register", status_code=status.HTTP_202_ACCEPTED, response_model=Accepted)
def register(body: RegisterRequest, request: Request, uow: UowDep) -> Accepted:
    _limiter(request).hit(REGISTER_PER_IP, _ip(request))
    _limiter(request).hit(EMAIL_SEND_PER_EMAIL, body.email)
    user = service.register(uow, body.email, body.password, _web(request))
    if user is not None:
        workspaces.create_workspace(uow, user.id, PERSONAL_WORKSPACE_NAME)
    uow.commit()
    return Accepted(
        message="If this address can be registered, a verification email is on its way."
    )


@router.post("/verify-email", response_model=Done)
def verify_email(body: TokenRequest, request: Request, uow: UowDep) -> Done:
    _limiter(request).hit(TOKEN_USE_PER_IP, _ip(request))
    service.verify_email(uow, body.token)
    uow.commit()
    return Done()


@router.post("/verify-email/resend", status_code=status.HTTP_202_ACCEPTED, response_model=Accepted)
def resend_verification(body: EmailRequest, request: Request, uow: UowDep) -> Accepted:
    _limiter(request).hit(EMAIL_SEND_PER_IP, _ip(request))
    _limiter(request).hit(EMAIL_SEND_PER_EMAIL, body.email)
    service.resend_verification(uow, body.email, _web(request))
    uow.commit()
    return Accepted(message="If this address has an unverified account, a new link is on its way.")


@router.post("/login", response_model=UserOut)
def login(body: LoginRequest, request: Request, response: Response, uow: UowDep) -> UserOut:
    _limiter(request).hit(LOGIN_PER_IP, _ip(request))
    _limiter(request).hit(LOGIN_PER_EMAIL, body.email)
    user, token = service.login(uow, body.email, body.password, request.headers.get("user-agent"))
    uow.commit()
    settings = request.app.state.settings
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(service.SESSION_TTL.total_seconds()),
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
        path="/",
    )
    return _user_out(user.id, uow)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(auth: CurrentUser, request: Request, uow: UowDep) -> Response:
    service.logout(uow, auth)
    uow.commit()
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(
        SESSION_COOKIE,
        path="/",
        httponly=True,
        secure=request.app.state.settings.session_cookie_secure,
        samesite="lax",
    )
    return response


@router.get("/me", response_model=UserOut)
def me(auth: CurrentUser, uow: UowDep) -> UserOut:
    return _user_out(auth.user_id, uow)


@router.get("/sessions", response_model=list[SessionOut])
def sessions(auth: CurrentUser, uow: UowDep) -> list[SessionOut]:
    return [
        SessionOut(
            id=s.id,
            created_at=s.created_at,
            last_seen_at=s.last_seen_at,
            expires_at=s.expires_at,
            user_agent=s.user_agent,
            current=s.id == auth.session_id,
        )
        for s in service.list_sessions(uow.db, auth.user_id)
    ]


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_session(session_id: uuid.UUID, auth: CurrentUser, uow: UowDep) -> Response:
    service.revoke_session(uow, auth, session_id)
    uow.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/password-reset/request", status_code=status.HTTP_202_ACCEPTED, response_model=Accepted
)
def request_password_reset(body: EmailRequest, request: Request, uow: UowDep) -> Accepted:
    _limiter(request).hit(EMAIL_SEND_PER_IP, _ip(request))
    _limiter(request).hit(EMAIL_SEND_PER_EMAIL, body.email)
    service.request_password_reset(uow, body.email, _web(request))
    uow.commit()
    return Accepted(message="If this address has an account, a reset link is on its way.")


@router.post("/password-reset/confirm", response_model=Done)
def confirm_password_reset(body: PasswordResetConfirm, request: Request, uow: UowDep) -> Done:
    _limiter(request).hit(TOKEN_USE_PER_IP, _ip(request))
    service.confirm_password_reset(uow, body.token, body.new_password)
    uow.commit()
    return Done()


@router.post("/password/change", response_model=Done)
def change_password(body: PasswordChange, auth: CurrentUser, uow: UowDep) -> Done:
    service.change_password(uow, auth, body.current_password, body.new_password)
    uow.commit()
    return Done()

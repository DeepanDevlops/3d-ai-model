"""Identity service: accounts, email verification, password reset and login sessions.

Anti-enumeration rules (SEC-01 applied to accounts):
- register, resend-verification and reset-request return the same answer whether or not the
  email is registered, and do the same expensive work (one argon2 hash) on both paths;
- login answers INVALID_CREDENTIALS for an unknown email, a wrong password or a disabled
  account alike. EMAIL_NOT_VERIFIED is returned only after the correct password.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from image2mesh_api import tokens
from image2mesh_api.db import UnitOfWork, utcnow
from image2mesh_api.errors import AppError, not_found
from image2mesh_api.mail import MailMessage
from image2mesh_api.modules.audit import service as audit
from image2mesh_api.modules.identity import passwords
from image2mesh_api.modules.identity.models import AuthSession, EmailToken, User

SESSION_TTL = timedelta(days=7)
LAST_SEEN_RESOLUTION = timedelta(minutes=5)
VERIFY_EMAIL_TTL = timedelta(hours=24)
RESET_PASSWORD_TTL = timedelta(minutes=30)
USER_AGENT_MAX = 200


def _invalid_credentials() -> AppError:
    return AppError(401, "INVALID_CREDENTIALS", "Email or password is incorrect.")


def _invalid_token() -> AppError:
    return AppError(400, "INVALID_TOKEN", "This link is invalid or has expired.")


@dataclass(frozen=True)
class Authenticated:
    user_id: uuid.UUID
    email: str
    session_id: uuid.UUID


# --------------------------------------------------------------------------- lookups


def get_user(db: Session, user_id: uuid.UUID) -> User | None:
    return db.get(User, user_id)


def emails_for(db: Session, user_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not user_ids:
        return {}
    rows = db.execute(select(User.id, User.email).where(User.id.in_(user_ids)))
    return {row.id: row.email for row in rows}


def user_id_for_email(db: Session, email: str) -> uuid.UUID | None:
    return db.execute(select(User.id).where(User.email == email)).scalar_one_or_none()


# --------------------------------------------------------------------------- email tokens


def _issue_email_token(db: Session, user_id: uuid.UUID, purpose: str, ttl: timedelta) -> str:
    now = utcnow()
    # Only the newest link of each kind works.
    db.execute(
        update(EmailToken)
        .where(
            EmailToken.user_id == user_id,
            EmailToken.purpose == purpose,
            EmailToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    token, token_hash = tokens.new_token()
    db.add(
        EmailToken(user_id=user_id, purpose=purpose, token_hash=token_hash, expires_at=now + ttl)
    )
    return token


def _consume_email_token(db: Session, token: str, purpose: str) -> User:
    if not tokens.well_formed(token):
        raise _invalid_token()
    row = db.execute(
        select(EmailToken)
        .where(EmailToken.token_hash == tokens.digest(token), EmailToken.purpose == purpose)
        .with_for_update()
    ).scalar_one_or_none()
    now = utcnow()
    if row is None or row.used_at is not None or row.expires_at <= now:
        raise _invalid_token()
    user = db.get(User, row.user_id)
    if user is None or user.status != "active":
        raise _invalid_token()
    row.used_at = now
    return user


def _link(web_base_url: str, path: str, token: str) -> str:
    return f"{web_base_url.rstrip('/')}{path}?token={token}"


# --------------------------------------------------------------------------- registration


def register(uow: UnitOfWork, email: str, password: str, web_base_url: str) -> User | None:
    """Create an unverified account. Returns the new user, or None if the email was taken."""
    password_hash = passwords.hash_password(password)  # on both paths: equal cost
    existing = uow.db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if existing is not None:
        uow.send_after_commit(
            MailMessage(
                to=email,
                subject="Image2Mesh AI: sign-up attempt",
                body=(
                    "Someone tried to create an Image2Mesh AI account with this email address, "
                    "but an account already exists. If this was you, sign in or reset your "
                    f"password at {web_base_url.rstrip('/')}/login . Otherwise ignore this email."
                ),
                template="account_exists",
            )
        )
        return None
    user = User(email=email, password_hash=password_hash)
    uow.db.add(user)
    uow.db.flush()
    token = _issue_email_token(uow.db, user.id, "verify_email", VERIFY_EMAIL_TTL)
    uow.send_after_commit(_verification_mail(email, web_base_url, token))
    audit.record(
        uow.db,
        "user.registered",
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
        request_id=uow.request_id,
    )
    return user


def _verification_mail(email: str, web_base_url: str, token: str) -> MailMessage:
    return MailMessage(
        to=email,
        subject="Image2Mesh AI: verify your email",
        body=(
            "Confirm your email address to finish creating your account:\n\n"
            f"{_link(web_base_url, '/verify-email', token)}\n\n"
            f"The link expires in {int(VERIFY_EMAIL_TTL.total_seconds() // 3600)} hours."
        ),
        template="verify_email",
    )


def verify_email(uow: UnitOfWork, token: str) -> None:
    user = _consume_email_token(uow.db, token, "verify_email")
    if user.email_verified_at is None:
        user.email_verified_at = utcnow()
    audit.record(
        uow.db,
        "user.email_verified",
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
        request_id=uow.request_id,
    )


def resend_verification(uow: UnitOfWork, email: str, web_base_url: str) -> None:
    user = uow.db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if user is None or user.status != "active" or user.email_verified_at is not None:
        return
    token = _issue_email_token(uow.db, user.id, "verify_email", VERIFY_EMAIL_TTL)
    uow.send_after_commit(_verification_mail(email, web_base_url, token))


# --------------------------------------------------------------------------- sessions


def login(uow: UnitOfWork, email: str, password: str, user_agent: str | None) -> tuple[User, str]:
    user = uow.db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if user is None:
        passwords.burn_verification_time(password)
        audit.record(
            uow.db,
            "auth.login_failed",
            request_id=uow.request_id,
            details={"reason": "invalid_credentials"},
        )
        uow.commit()
        raise _invalid_credentials()
    if not passwords.verify_password(user.password_hash, password) or user.status != "active":
        audit.record(
            uow.db,
            "auth.login_failed",
            target_type="user",
            target_id=user.id,
            request_id=uow.request_id,
            details={"reason": "invalid_credentials"},
        )
        uow.commit()
        raise _invalid_credentials()
    if user.email_verified_at is None:
        raise AppError(403, "EMAIL_NOT_VERIFIED", "Verify your email address before signing in.")
    if passwords.needs_rehash(user.password_hash):
        user.password_hash = passwords.hash_password(password)
    token = _create_session(uow.db, user.id, user_agent)
    audit.record(
        uow.db,
        "auth.login_succeeded",
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
        request_id=uow.request_id,
    )
    return user, token


def _create_session(db: Session, user_id: uuid.UUID, user_agent: str | None) -> str:
    now = utcnow()
    token, token_hash = tokens.new_token()
    db.add(
        AuthSession(
            user_id=user_id,
            token_hash=token_hash,
            last_seen_at=now,
            expires_at=now + SESSION_TTL,
            user_agent=(user_agent or None) and user_agent[:USER_AGENT_MAX],
        )
    )
    return token


def authenticate(db: Session, token: str) -> Authenticated | None:
    """Resolve a session cookie. Returns None for anything not currently valid."""
    if not tokens.well_formed(token):
        return None
    now = utcnow()
    row = db.execute(
        select(AuthSession, User)
        .join(User, User.id == AuthSession.user_id)
        .where(
            AuthSession.token_hash == tokens.digest(token),
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > now,
            User.status == "active",
        )
    ).one_or_none()
    if row is None:
        return None
    session, user = row._tuple()
    if now - session.last_seen_at > LAST_SEEN_RESOLUTION:
        session.last_seen_at = now
        db.commit()  # nothing else is pending at authentication time
    return Authenticated(user_id=user.id, email=user.email, session_id=session.id)


def logout(uow: UnitOfWork, auth: Authenticated) -> None:
    _revoke(uow.db, auth.session_id)
    audit.record(
        uow.db,
        "auth.logout",
        actor_user_id=auth.user_id,
        target_type="session",
        target_id=auth.session_id,
        request_id=uow.request_id,
    )


def _revoke(db: Session, session_id: uuid.UUID) -> None:
    db.execute(
        update(AuthSession)
        .where(AuthSession.id == session_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )


def _revoke_all(db: Session, user_id: uuid.UUID, *, keep: uuid.UUID | None = None) -> int:
    stmt = update(AuthSession).where(
        AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None)
    )
    if keep is not None:
        stmt = stmt.where(AuthSession.id != keep)
    return len(db.execute(stmt.values(revoked_at=utcnow()).returning(AuthSession.id)).all())


def list_sessions(db: Session, user_id: uuid.UUID) -> list[AuthSession]:
    return list(
        db.execute(
            select(AuthSession)
            .where(
                AuthSession.user_id == user_id,
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > utcnow(),
            )
            .order_by(AuthSession.created_at.desc())
        ).scalars()
    )


def revoke_session(uow: UnitOfWork, auth: Authenticated, session_id: uuid.UUID) -> None:
    session = uow.db.get(AuthSession, session_id)
    # Another user's session id gets the same answer as a random id.
    if session is None or session.user_id != auth.user_id or session.revoked_at is not None:
        raise not_found()
    _revoke(uow.db, session_id)
    audit.record(
        uow.db,
        "auth.session_revoked",
        actor_user_id=auth.user_id,
        target_type="session",
        target_id=session_id,
        request_id=uow.request_id,
    )


# --------------------------------------------------------------------------- passwords


def request_password_reset(uow: UnitOfWork, email: str, web_base_url: str) -> None:
    user = uow.db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if user is None or user.status != "active":
        return
    token = _issue_email_token(uow.db, user.id, "reset_password", RESET_PASSWORD_TTL)
    uow.send_after_commit(
        MailMessage(
            to=email,
            subject="Image2Mesh AI: reset your password",
            body=(
                "Use this link to choose a new password:\n\n"
                f"{_link(web_base_url, '/reset-password', token)}\n\n"
                f"It expires in {int(RESET_PASSWORD_TTL.total_seconds() // 60)} minutes. "
                "If you did not ask for this, ignore this email; your password is unchanged."
            ),
            template="reset_password",
        )
    )
    audit.record(
        uow.db,
        "auth.password_reset_requested",
        target_type="user",
        target_id=user.id,
        request_id=uow.request_id,
    )


def confirm_password_reset(uow: UnitOfWork, token: str, new_password: str) -> None:
    user = _consume_email_token(uow.db, token, "reset_password")
    user.password_hash = passwords.hash_password(new_password)
    if user.email_verified_at is None:
        user.email_verified_at = utcnow()  # receiving the link proves control of the address
    revoked = _revoke_all(uow.db, user.id)
    audit.record(
        uow.db,
        "auth.password_reset_completed",
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
        request_id=uow.request_id,
        details={"sessions_revoked": revoked},
    )


def change_password(
    uow: UnitOfWork, auth: Authenticated, current_password: str, new_password: str
) -> None:
    user = uow.db.get(User, auth.user_id)
    if user is None or not passwords.verify_password(user.password_hash, current_password):
        raise AppError(400, "INVALID_CURRENT_PASSWORD", "The current password is incorrect.")
    user.password_hash = passwords.hash_password(new_password)
    revoked = _revoke_all(uow.db, user.id, keep=auth.session_id)
    audit.record(
        uow.db,
        "auth.password_changed",
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
        request_id=uow.request_id,
        details={"other_sessions_revoked": revoked},
    )


# --------------------------------------------------------------------------- platform admins


def is_platform_admin(db: Session, user_id: uuid.UUID) -> bool:
    user = db.get(User, user_id)
    return bool(user is not None and user.status == "active" and user.is_platform_admin)


def set_platform_admin(db: Session, email: str, value: bool, *, request_id: str) -> bool:
    """Grant or revoke platform admin (D-43). Command line only; never exposed over HTTP.

    Returns False when no account has this email. The change is audited.
    """
    user = db.execute(select(User).where(User.email == email.strip().lower())).scalar_one_or_none()
    if user is None:
        return False
    if user.is_platform_admin != value:
        user.is_platform_admin = value
        audit.record(
            db,
            "platform_admin.granted" if value else "platform_admin.revoked",
            target_type="user",
            target_id=user.id,
            request_id=request_id,
            details={"via": "cli"},
        )
    return True


def list_platform_admins(db: Session) -> list[str]:
    rows = db.execute(
        select(User.email).where(User.is_platform_admin.is_(True)).order_by(User.email)
    )
    return list(rows.scalars())

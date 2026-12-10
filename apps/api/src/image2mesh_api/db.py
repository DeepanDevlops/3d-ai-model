"""Database plumbing: declarative base, engine factory and the per-request unit of work.

Handlers are synchronous (FastAPI runs them in a thread pool) and use SQLAlchemy 2.0 sync
sessions. A handler commits explicitly through ``UnitOfWork.commit()`` before it returns, so
the commit never depends on when dependency teardown runs. Mail queued during the request is
sent only after a successful commit, so a rolled-back request never emails a token that was
not stored.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Annotated

from fastapi import Depends, Request
from sqlalchemy import Engine, MetaData, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

if TYPE_CHECKING:
    from image2mesh_api.mail import Mailer, MailMessage

logger = logging.getLogger(__name__)

# Stable constraint names so Alembic migrations and drift checks are deterministic.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def sqlalchemy_url(url: str) -> str:
    """Accept a plain libpq URL (as used by psycopg and docs) and select the psycopg 3 driver."""
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


def make_engine(database_url: str, *, connect_timeout: int = 5) -> Engine:
    return create_engine(
        sqlalchemy_url(database_url),
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        connect_args={"connect_timeout": connect_timeout},
    )


class UnitOfWork:
    """One database transaction per request plus mail to send once it commits."""

    def __init__(self, db: Session, mailer: Mailer, request_id: str | None) -> None:
        self.db = db
        self.request_id = request_id
        self._mailer = mailer
        self._outbox: list[MailMessage] = []
        self.committed = False

    def send_after_commit(self, message: MailMessage) -> None:
        self._outbox.append(message)

    def commit(self) -> None:
        self.db.commit()
        self.committed = True
        outbox, self._outbox = self._outbox, []
        for message in outbox:
            try:
                self._mailer.send(message)
            except Exception:
                # The state change is durable; the user can ask for the mail again.
                logger.exception(
                    "mail delivery failed", extra={"context": {"template": message.template}}
                )


def get_uow(request: Request) -> Iterator[UnitOfWork]:
    factory: sessionmaker[Session] = request.app.state.session_factory
    request_id = getattr(request.state, "request_id", None)
    db = factory()
    uow = UnitOfWork(
        db, request.app.state.mailer, request_id if isinstance(request_id, str) else None
    )
    try:
        yield uow
    finally:
        if not uow.committed:
            db.rollback()
        db.close()


UowDep = Annotated[UnitOfWork, Depends(get_uow)]

"""Outbound mail behind a small interface.

Phase 2 ships only a development mail sink (PB Phase 2 allows one): messages are written as
``.eml`` files to ``MAIL_DIR`` so a developer can open the verification or reset link. There is
no real mail provider yet, so the API refuses to start with ``APP_ENV=production`` (see
``build_mailer``). Mail bodies contain one-time tokens: they are never logged.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path
from typing import Protocol

from image2mesh_api.config import Settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class MailMessage:
    to: str
    subject: str
    body: str
    template: str  # stable name for logs and tests, e.g. "verify_email"


class Mailer(Protocol):
    def send(self, message: MailMessage) -> None: ...


class MailerNotConfiguredError(RuntimeError):
    pass


class FileMailSink:
    """Development only. Writes each message to its own file."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def send(self, message: MailMessage) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        msg = EmailMessage()
        msg["To"] = message.to
        msg["From"] = "Image2Mesh AI (development) <no-reply@localhost>"
        msg["Subject"] = message.subject
        # 8bit keeps long lines intact; the default (quoted-printable) would split the
        # one-time link across lines and make it unusable when copied.
        msg.set_content(message.body, cte="8bit")
        path = self.directory / f"{message.template}-{uuid.uuid4().hex}.eml"
        path.write_bytes(bytes(msg))
        logger.info("development mail written", extra={"context": {"template": message.template}})


def build_mailer(settings: Settings) -> Mailer:
    if settings.app_env == "production":
        raise MailerNotConfiguredError(
            "no production mail provider is configured; the development file sink "
            "cannot be used with APP_ENV=production"
        )
    return FileMailSink(settings.mail_dir)

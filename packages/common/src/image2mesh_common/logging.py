"""Structured JSON logging (NFR-07) using only the standard library.

Each record is one JSON object per line. Context such as request_id or job_id is passed
with ``extra={"context": {...}}``. Never log secrets, passwords, tokens or image content.
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any

_RESERVED = set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__) | {"message", "context"}


class JsonFormatter(logging.Formatter):
    def __init__(self, service: str) -> None:
        super().__init__()
        self._service = service

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "service": self._service,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        context = getattr(record, "context", None)
        if isinstance(context, dict):
            payload.update({k: v for k, v in context.items() if k not in payload})
        extras = {k: v for k, v in record.__dict__.items() if k not in _RESERVED}
        payload.update({k: v for k, v in extras.items() if k not in payload})
        if record.exc_info:
            # Internal diagnostics only: logs are never returned to users (SEC-10).
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(service: str, level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter(service))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level.upper())

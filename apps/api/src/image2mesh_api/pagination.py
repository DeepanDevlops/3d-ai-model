"""Opaque keyset cursors for "newest first" listings (PRD §10: ?limit=&cursor=).

A cursor encodes the (created_at, id) of the last item returned. It carries no tenant data;
the query that uses it is always scoped by workspace, so a cursor from one workspace cannot
reveal anything about another.
"""

from __future__ import annotations

import base64
import binascii
import json
import uuid
from dataclasses import dataclass
from datetime import datetime

from image2mesh_api.errors import AppError

DEFAULT_LIMIT = 20
MAX_LIMIT = 100


@dataclass(frozen=True)
class Cursor:
    created_at: datetime
    id: uuid.UUID


def encode(cursor: Cursor) -> str:
    raw = json.dumps([cursor.created_at.isoformat(), str(cursor.id)], separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode(value: str) -> Cursor:
    try:
        padded = value + "=" * (-len(value) % 4)
        created_at, ident = json.loads(base64.urlsafe_b64decode(padded.encode()))
        parsed = Cursor(datetime.fromisoformat(created_at), uuid.UUID(ident))
    except (ValueError, TypeError, binascii.Error, json.JSONDecodeError) as exc:
        raise AppError(422, "INVALID_CURSOR", "The pagination cursor is invalid.") from exc
    if parsed.created_at.tzinfo is None:
        raise AppError(422, "INVALID_CURSOR", "The pagination cursor is invalid.")
    return parsed

"""Opaque bearer secrets (session cookies, email links, invitations).

The client gets 32 random bytes (URL-safe base64). The database stores only their SHA-256
digest, so a database leak does not yield usable sessions or links. A slow hash is not needed:
the input has 256 bits of entropy and cannot be brute-forced.
"""

from __future__ import annotations

import hashlib
import re
import secrets

TOKEN_BYTES = 32
# token_urlsafe(32) yields 43 characters; anything else is rejected before touching the DB.
_TOKEN_SHAPE = re.compile(r"^[A-Za-z0-9_-]{43}$")


def new_token() -> tuple[str, bytes]:
    """Return (token for the client, digest for the database)."""
    token = secrets.token_urlsafe(TOKEN_BYTES)
    return token, digest(token)


def digest(token: str) -> bytes:
    return hashlib.sha256(token.encode("ascii", errors="replace")).digest()


def well_formed(token: str) -> bool:
    return bool(_TOKEN_SHAPE.match(token))

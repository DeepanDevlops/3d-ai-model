"""Password hashing with argon2id (argon2-cffi defaults: t=3, m=64 MiB, p=4, the RFC 9106
"second recommended" profile). Hashes carry their own parameters, so raising them later only
needs ``needs_rehash`` on the next successful login."""

from __future__ import annotations

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_hasher = PasswordHasher()

# Verified against when the email is unknown, so a login for a missing account costs the same
# time as one for an existing account (no user enumeration by timing).
_DUMMY_HASH = _hasher.hash("image2mesh-timing-equaliser")

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 128


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def burn_verification_time(password: str) -> None:
    verify_password(_DUMMY_HASH, password)


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)

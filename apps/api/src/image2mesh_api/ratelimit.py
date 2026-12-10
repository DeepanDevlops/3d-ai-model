"""Fixed-window rate limiting in Redis (SEC-05).

Used on unauthenticated auth endpoints. If Redis cannot be reached the limiter fails
**closed** (503): an outage must not switch off brute-force protection.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from typing import Protocol

from redis import Redis
from redis.exceptions import RedisError

from image2mesh_api.errors import AppError

logger = logging.getLogger(__name__)

KEY_PREFIX = "image2mesh:rl"


@dataclass(frozen=True)
class Limit:
    name: str
    max_requests: int
    window_seconds: int


class RateLimiter(Protocol):
    def hit(self, limit: Limit, subject: str) -> None:
        """Count one request; raise AppError(429) once the window's budget is spent."""
        ...


def subject_key(value: str) -> str:
    # Hash subjects such as email addresses so Redis never holds them in clear.
    return hashlib.sha256(value.encode()).hexdigest()[:32]


class RedisRateLimiter:
    def __init__(self, client: Redis) -> None:
        self._client = client

    def hit(self, limit: Limit, subject: str) -> None:
        key = f"{KEY_PREFIX}:{limit.name}:{subject_key(subject)}"
        try:
            pipe = self._client.pipeline()
            pipe.incr(key)
            pipe.expire(key, limit.window_seconds, nx=True)
            pipe.ttl(key)
            count, _, ttl = pipe.execute()
        except RedisError as exc:
            logger.error("rate limiter unavailable", extra={"context": {"limit": limit.name}})
            raise AppError(
                503, "SERVICE_UNAVAILABLE", "Service temporarily unavailable. Try again shortly."
            ) from exc
        if int(count) > limit.max_requests:
            retry_after = max(1, int(ttl))
            raise AppError(
                429,
                "RATE_LIMITED",
                "Too many requests. Try again later.",
                headers={"Retry-After": str(retry_after)},
            )


# Budgets for unauthenticated endpoints. Per-IP limits slow spraying; per-email limits slow
# targeted guessing of one account even across many IPs.
LOGIN_PER_IP = Limit("login_ip", 20, 15 * 60)
LOGIN_PER_EMAIL = Limit("login_email", 5, 15 * 60)
REGISTER_PER_IP = Limit("register_ip", 10, 60 * 60)
EMAIL_SEND_PER_IP = Limit("email_send_ip", 10, 60 * 60)
EMAIL_SEND_PER_EMAIL = Limit("email_send_email", 3, 60 * 60)
TOKEN_USE_PER_IP = Limit("token_use_ip", 20, 15 * 60)

"""Redis dispatch (D-50): a dispatch message is only a hint that a job may be claimable.

Messages are sent after the database commit. A lost message is re-sent by the sweeper
(``job_redispatch_after_seconds``); a duplicate is harmless because claiming checks and takes
the lease in PostgreSQL.
"""

from __future__ import annotations

import logging
from typing import Protocol

from redis import Redis

from image2mesh_api.modules.jobs.service import Dispatch

logger = logging.getLogger(__name__)


class Dispatcher(Protocol):
    def send(self, items: list[Dispatch]) -> None: ...


class RedisDispatcher:
    def __init__(self, client: Redis) -> None:
        self._client = client

    def send(self, items: list[Dispatch]) -> None:
        for item in items:
            try:
                self._client.lpush(item.queue, item.message.model_dump_json())
            except Exception:  # the sweeper re-dispatches from PostgreSQL
                logger.warning(
                    "job dispatch failed; the sweeper will retry",
                    exc_info=True,
                    extra={"context": {"job_id": item.message.job_id}},
                )


class MemoryDispatcher:
    """For tests: records what would have been sent."""

    def __init__(self) -> None:
        self.sent: list[Dispatch] = []

    def send(self, items: list[Dispatch]) -> None:
        self.sent.extend(items)

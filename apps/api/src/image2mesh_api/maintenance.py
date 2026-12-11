"""Maintenance tasks, safe to run repeatedly (e.g. from cron):

    python -m image2mesh_api.maintenance cleanup
    python -m image2mesh_api.maintenance sync-engines
    python -m image2mesh_api.maintenance sweep-jobs [--loop SECONDS]

- expires uploads past their deadline and deletes their quarantined bytes;
- deletes stored objects marked for purging (removed images, deleted projects) whose
  deletion did not finish right after the request.

``sync-engines`` copies the shared engine catalogue into the registry table (new engines
start disabled; see engine_registry.service.sync_catalog). Run it after every migration.

``sweep-jobs`` recovers expired job leases, expires stale jobs and re-dispatches lost queue
messages (jobs.sweeper). With ``--loop`` it repeats until stopped (``dev.sh sweeper``).
"""

from __future__ import annotations

import argparse
import signal
import sys
import threading

from redis import Redis
from sqlalchemy.orm import Session

from image2mesh_api import models_registry
from image2mesh_api.config import get_settings
from image2mesh_api.db import make_engine, utcnow
from image2mesh_api.modules.assets import service as assets
from image2mesh_api.modules.engine_registry import service as engines
from image2mesh_api.modules.jobs import service as jobs
from image2mesh_api.modules.jobs.dispatch import RedisDispatcher
from image2mesh_api.modules.jobs.sweeper import sweep
from image2mesh_api.storage import LocalObjectStore
from image2mesh_common.logging import configure_logging

# Standalone commands load every table so foreign keys between modules resolve.
_ = models_registry


def cleanup() -> dict[str, int]:
    settings = get_settings()
    engine = make_engine(settings.database_url.get_secret_value())
    store = LocalObjectStore(settings.storage_dir)
    try:
        with Session(engine) as db:
            expired = assets.expire_uploads(db, store)
            db.commit()
            purged = 0
            while batch := assets.purge_pending(db, store, request_id="maintenance"):
                db.commit()
                purged += batch
    finally:
        engine.dispose()
    return {"uploads_expired": expired, "objects_purged": purged}


def sync_engines() -> dict[str, int]:
    settings = get_settings()
    engine = make_engine(settings.database_url.get_secret_value())
    try:
        with Session(engine) as db:
            result = engines.sync_catalog(
                db, production=settings.app_env == "production", request_id="maintenance"
            )
            db.commit()
    finally:
        engine.dispose()
    return {
        "engines_registered": len(result.registered),
        "engines_changed": len(result.changed),
        "engines_retired": len(result.retired),
    }


def sweep_jobs(loop_seconds: float | None = None) -> dict[str, int]:
    settings = get_settings()
    engine = make_engine(settings.database_url.get_secret_value())
    redis = Redis.from_url(settings.redis_url.get_secret_value(), socket_timeout=5)
    dispatcher = RedisDispatcher(redis)
    stop = threading.Event()
    if loop_seconds is not None:
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, lambda *_: stop.set())
    totals: dict[str, int] = {}
    try:
        while True:
            with Session(engine) as db:
                out = jobs.Outbox()
                result = sweep(db, settings, utcnow(), out)
                db.commit()
            dispatcher.send(out.dispatches)
            for key, value in result.as_dict().items():
                totals[key] = totals.get(key, 0) + value
            if loop_seconds is None or stop.wait(loop_seconds):
                break
    finally:
        redis.close()
        engine.dispose()
    return totals


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="image2mesh_api.maintenance")
    parser.add_argument("task", choices=["cleanup", "sync-engines", "sweep-jobs"])
    parser.add_argument("--loop", type=float, default=None, metavar="SECONDS")
    args = parser.parse_args(argv)
    configure_logging("maintenance", get_settings().log_level)
    if args.task == "cleanup":
        result = cleanup()
    elif args.task == "sync-engines":
        result = sync_engines()
    else:
        result = sweep_jobs(args.loop)
    sys.stdout.write(" ".join(f"{k}={v}" for k, v in result.items()) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

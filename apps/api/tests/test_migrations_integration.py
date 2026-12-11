"""Migrations from an empty database, schema drift and rollback (PB Phase 2 verification)."""

from __future__ import annotations

import os

import psycopg
import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine

from image2mesh_api.db import sqlalchemy_url
from image2mesh_api.models_registry import Base

from .dbtools import downgrade, recreate_database, upgrade

pytestmark = pytest.mark.integration

EXPECTED_TABLES = {
    "alembic_version",
    "assets",
    "audit_events",
    "auth_sessions",
    "email_tokens",
    "engines",
    "jobs",
    "job_events",
    "quality_reports",
    "input_images",
    "input_sets",
    "projects",
    "uploads",
    "users",
    "workspace_invitations",
    "workspace_members",
    "workspaces",
}


def _tables(url: str) -> set[str]:
    with psycopg.connect(url) as conn:
        return {
            r[0]
            for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        }


def _drift(url: str) -> list[object]:
    engine = create_engine(sqlalchemy_url(url))
    try:
        with engine.connect() as conn:
            ctx = MigrationContext.configure(
                conn, opts={"compare_type": True, "compare_server_default": True}
            )
            return list(compare_metadata(ctx, Base.metadata))
    finally:
        engine.dispose()


def test_upgrade_from_empty_downgrade_and_upgrade_again() -> None:
    url = recreate_database(os.environ["DATABASE_URL"], "image2mesh_migration_test")
    assert _tables(url) == set()

    upgrade(url)
    assert _tables(url) == EXPECTED_TABLES
    assert _drift(url) == [], "models and migrations disagree"

    downgrade(url, "base")
    assert _tables(url) == {"alembic_version"}
    with psycopg.connect(url) as conn:
        functions = conn.execute(
            "SELECT count(*) FROM pg_proc WHERE proname = 'audit_events_append_only'"
        ).fetchone()
    assert functions == (0,)

    upgrade(url)
    assert _tables(url) == EXPECTED_TABLES
    assert _drift(url) == []


def test_constraints_reject_invalid_rows() -> None:
    url = recreate_database(os.environ["DATABASE_URL"], "image2mesh_migration_test")
    upgrade(url)
    bad_statements = [
        # email must be stored normalised
        "INSERT INTO users (id, email, password_hash, status) "
        "VALUES (gen_random_uuid(), 'Mixed@Case.test', 'x', 'active')",
        "INSERT INTO users (id, email, password_hash, status) "
        "VALUES (gen_random_uuid(), 'a@b.test', 'x', 'superuser')",
        "INSERT INTO workspaces (id, name) VALUES (gen_random_uuid(), '   ')",
        # project in a workspace that does not exist
        "INSERT INTO projects (id, workspace_id, name) "
        "VALUES (gen_random_uuid(), gen_random_uuid(), 'p')",
    ]
    for sql in bad_statements:
        with psycopg.connect(url) as conn, pytest.raises(psycopg.errors.IntegrityError):
            conn.execute(sql)

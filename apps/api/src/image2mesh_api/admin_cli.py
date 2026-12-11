"""Platform admin management (D-43). Run on a trusted host with database access:

    python -m image2mesh_api.admin_cli grant EMAIL
    python -m image2mesh_api.admin_cli revoke EMAIL
    python -m image2mesh_api.admin_cli list

There is deliberately no HTTP endpoint for this: holding a web session, however privileged,
is never enough to create another platform admin. Every change writes an audit event.
"""

from __future__ import annotations

import argparse
import sys

from sqlalchemy.orm import Session

from image2mesh_api import models_registry
from image2mesh_api.config import get_settings
from image2mesh_api.db import make_engine
from image2mesh_api.modules.identity import service as identity
from image2mesh_common.logging import configure_logging

# Standalone commands load every table so foreign keys between modules resolve.
_ = models_registry


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="image2mesh_api.admin_cli")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("grant", "revoke"):
        sub.add_parser(name).add_argument("email")
    sub.add_parser("list")
    args = parser.parse_args(argv)

    settings = get_settings()
    configure_logging("admin-cli", settings.log_level)
    engine = make_engine(settings.database_url.get_secret_value())
    try:
        with Session(engine) as db:
            if args.command == "list":
                for email in identity.list_platform_admins(db):
                    sys.stdout.write(email + "\n")
                return 0
            granted = args.command == "grant"
            if not identity.set_platform_admin(db, args.email, granted, request_id="admin-cli"):
                sys.stderr.write("no account with that email\n")
                return 1
            db.commit()
            sys.stdout.write(f"platform admin {'granted' if granted else 'revoked'}\n")
            return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    sys.exit(main())

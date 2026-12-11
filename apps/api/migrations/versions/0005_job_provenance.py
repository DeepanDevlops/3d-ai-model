"""Job provenance (Phase 5).

Hand-reviewed after autogenerate: one nullable JSONB column holding what really ran for a
job (revisions, checkpoint hash, licence, seed, runtime, VRAM peak, input and raw-output
hashes). Nullable because jobs finished before Phase 5 have none.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-11 21:00:16.189650

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "jobs", sa.Column("provenance", postgresql.JSONB(astext_type=sa.Text()), nullable=True)
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("jobs", "provenance")

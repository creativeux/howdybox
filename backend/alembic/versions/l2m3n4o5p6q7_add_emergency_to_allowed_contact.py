"""add emergency flag to allowed_contact

Adds a per-contact `emergency` flag: emergency contacts ring any hour (bypass
operating hours), regular allowed contacts are subject to the schedule.
Existing rows are backfilled to true to preserve current behavior (today all
allowed contacts bypass hours).

Revision ID: l2m3n4o5p6q7
Revises: k1l2m3n4o5p6
Create Date: 2026-06-28 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "l2m3n4o5p6q7"
down_revision: str | Sequence[str] | None = "k1l2m3n4o5p6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add emergency column (default false), backfill existing rows to true."""
    op.add_column(
        "allowed_contact",
        sa.Column(
            "emergency",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.execute("UPDATE allowed_contact SET emergency = true")


def downgrade() -> None:
    """Drop the emergency column."""
    op.drop_column("allowed_contact", "emergency")

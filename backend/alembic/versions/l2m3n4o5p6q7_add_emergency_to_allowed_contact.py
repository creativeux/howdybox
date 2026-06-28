"""add emergency flag to allowed_contact

Adds a per-contact `emergency` flag: emergency contacts ring any hour (bypass
operating hours), regular allowed contacts are subject to the schedule.
Existing rows default to false (regular allowed contacts); emergency status is
an explicit opt-in upgrade via the per-contact toggle.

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
    """Add emergency column defaulting to false (regular allowed contact)."""
    op.add_column(
        "allowed_contact",
        sa.Column(
            "emergency",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )


def downgrade() -> None:
    """Drop the emergency column."""
    op.drop_column("allowed_contact", "emergency")

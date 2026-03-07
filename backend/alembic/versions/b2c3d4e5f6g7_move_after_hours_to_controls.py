"""move after_hours_action from phone_schedule to parental_controls

Revision ID: b2c3d4e5f6g7
Revises: a1b2c3d4e5f6
Create Date: 2026-03-05 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel.sql.sqltypes

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b2c3d4e5f6g7"
down_revision: str | Sequence[str] | None = "a1b2c3d4e5f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Move after_hours_action from phone_schedule to parental_controls."""
    op.add_column(
        "parental_controls",
        sa.Column(
            "after_hours_action",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
            server_default="voicemail",
        ),
    )
    op.drop_column("phone_schedule", "after_hours_action")


def downgrade() -> None:
    """Revert: move after_hours_action back to phone_schedule."""
    op.add_column(
        "phone_schedule",
        sa.Column(
            "after_hours_action",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
            server_default="voicemail",
        ),
    )
    op.drop_column("parental_controls", "after_hours_action")

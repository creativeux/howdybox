"""add user_id column to diagnostic_snapshots

Revision ID: g7h8i9j0k1l2
Revises: f6g7h8i9j0k1
Create Date: 2026-03-08 12:01:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "g7h8i9j0k1l2"
down_revision: str | Sequence[str] | None = "f6g7h8i9j0k1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Add nullable column first
    op.add_column(
        "diagnostic_snapshots",
        sa.Column("user_id", sa.Uuid(), nullable=True),
    )
    # Backfill existing rows with the placeholder user
    op.execute(
        sa.text(
            "UPDATE diagnostic_snapshots "
            "SET user_id = '00000000-0000-0000-0000-000000000001' "
            "WHERE user_id IS NULL"
        )
    )
    # Add FK constraint
    with op.batch_alter_table("diagnostic_snapshots") as batch_op:
        batch_op.create_foreign_key(
            "fk_diagnostic_snapshots_user_id",
            "user",
            ["user_id"],
            ["id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("diagnostic_snapshots") as batch_op:
        batch_op.drop_constraint("fk_diagnostic_snapshots_user_id", type_="foreignkey")
    op.drop_column("diagnostic_snapshots", "user_id")

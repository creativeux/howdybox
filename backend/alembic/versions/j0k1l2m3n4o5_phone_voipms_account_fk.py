"""add voipms_account_id FK to phone, drop unique on voipms_account.account_id

Revision ID: j0k1l2m3n4o5
Revises: i9j0k1l2m3n4
Create Date: 2026-03-09 21:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "j0k1l2m3n4o5"
down_revision: str | Sequence[str] | None = "i9j0k1l2m3n4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Drop unique constraint on voipms_account.account_id
    #    (allow multiple VoIP.ms credential sets per account)
    with op.batch_alter_table("voipms_account") as batch_op:
        batch_op.drop_index("ix_voipms_account_account_id")
        batch_op.create_index(
            "ix_voipms_account_account_id",
            ["account_id"],
            unique=False,
        )

    # 2. Add voipms_account_id column to phone (nullable FK)
    #    and backfill from voipms_account before adding FK constraint.
    with op.batch_alter_table("phone") as batch_op:
        batch_op.add_column(
            sa.Column("voipms_account_id", sa.Uuid(), nullable=True),
        )

    # 3. Backfill: for each phone, find the VoipMsAccount with matching
    #    account_id (pre-migration there's at most one per account).
    #    Uses correlated subquery for SQLite + PostgreSQL compatibility.
    op.execute(
        sa.text(
            "UPDATE phone SET voipms_account_id = ("
            "  SELECT va.id FROM voipms_account va"
            "  WHERE va.account_id = phone.account_id"
            "  LIMIT 1"
            ")"
        )
    )

    # 4. Add FK constraint and index
    with op.batch_alter_table("phone") as batch_op:
        batch_op.create_index(
            "ix_phone_voipms_account_id",
            ["voipms_account_id"],
        )
        batch_op.create_foreign_key(
            "fk_phone_voipms_account_id",
            "voipms_account",
            ["voipms_account_id"],
            ["id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("phone") as batch_op:
        batch_op.drop_constraint("fk_phone_voipms_account_id", type_="foreignkey")
        batch_op.drop_index("ix_phone_voipms_account_id")
        batch_op.drop_column("voipms_account_id")

    # Restore unique constraint on voipms_account.account_id
    with op.batch_alter_table("voipms_account") as batch_op:
        batch_op.drop_index("ix_voipms_account_account_id")
        batch_op.create_index(
            "ix_voipms_account_account_id",
            ["account_id"],
            unique=True,
        )

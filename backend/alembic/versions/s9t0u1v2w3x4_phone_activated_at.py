"""add phone.activated_at

When setup finished for a phone. Nullable and never backfilled: existing
phones keep NULL, which the app reads as "not known".

Additive and safe while the previous release still serves (it never reads or
writes the column). Reversible: downgrade drops the column.

Revision ID: s9t0u1v2w3x4
Revises: r8s9t0u1v2w3
Create Date: 2026-12-06 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "s9t0u1v2w3x4"
down_revision: str | Sequence[str] | None = "r8s9t0u1v2w3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("phone", sa.Column("activated_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("phone", "activated_at")

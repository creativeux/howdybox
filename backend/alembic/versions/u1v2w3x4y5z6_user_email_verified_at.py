"""add user.email_verified_at

When the person proved they receive mail at their address. Nullable and never
backfilled: every existing user starts unconfirmed (nothing so far proved
it). Google users become confirmed at their next Google sign-in.

Additive and safe while the previous release still serves (it never reads or
writes the column). Reversible: downgrade drops the column.

Revision ID: u1v2w3x4y5z6
Revises: t0u1v2w3x4y5
Create Date: 2026-12-07 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "u1v2w3x4y5z6"
down_revision: str | Sequence[str] | None = "t0u1v2w3x4y5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("user", sa.Column("email_verified_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("user", "email_verified_at")

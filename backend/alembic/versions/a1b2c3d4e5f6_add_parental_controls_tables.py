"""add parental_controls tables

Revision ID: a1b2c3d4e5f6
Revises: c46007ab140d
Create Date: 2026-03-05 16:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel.sql.sqltypes

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a1b2c3d4e5f6"
down_revision: str | Sequence[str] | None = "c46007ab140d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "parental_controls",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "did",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column(
            "sub_account_id",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column(
            "voicemail_id",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("lock_international", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("did"),
    )
    op.create_index(
        "ix_parental_controls_did",
        "parental_controls",
        ["did"],
        unique=True,
    )

    op.create_table(
        "allowed_contact",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "did",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column(
            "phone_number",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column(
            "display_name",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column(
            "voipms_filtering_id",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("did", "phone_number", name="uq_contact_did_phone"),
    )
    op.create_index(
        "ix_allowed_contact_did",
        "allowed_contact",
        ["did"],
        unique=False,
    )

    op.create_table(
        "phone_schedule",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "did",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column(
            "schedule_type",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column("active_start", sa.Time(), nullable=False),
        sa.Column("active_end", sa.Time(), nullable=False),
        sa.Column(
            "after_hours_action",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column(
            "voipms_tc_id",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("did", "schedule_type", name="uq_schedule_did_type"),
    )
    op.create_index(
        "ix_phone_schedule_did",
        "phone_schedule",
        ["did"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_phone_schedule_did", table_name="phone_schedule")
    op.drop_table("phone_schedule")
    op.drop_index("ix_allowed_contact_did", table_name="allowed_contact")
    op.drop_table("allowed_contact")
    op.drop_index(
        "ix_parental_controls_did",
        table_name="parental_controls",
    )
    op.drop_table("parental_controls")

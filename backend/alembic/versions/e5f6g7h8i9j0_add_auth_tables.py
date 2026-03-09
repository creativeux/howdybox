"""add auth tables (user, oauth_account, auth_code) and FK constraints

Revision ID: e5f6g7h8i9j0
Revises: d4e5f6g7h8i9
Create Date: 2026-03-07 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel.sql.sqltypes

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e5f6g7h8i9j0"
down_revision: str | Sequence[str] | None = "d4e5f6g7h8i9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "user",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("name", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("avatar_url", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("password_hash", sa.String(), nullable=True),
        sa.Column("role", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_user_email"), "user", ["email"], unique=True)

    op.create_table(
        "oauth_account",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column(
            "provider_account_id",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column("email", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("provider", "provider_account_id"),
    )
    op.create_index(op.f("ix_oauth_account_user_id"), "oauth_account", ["user_id"])

    op.create_table(
        "auth_code",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("code", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("used", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_auth_code_code"), "auth_code", ["code"], unique=True)
    op.create_index(op.f("ix_auth_code_user_id"), "auth_code", ["user_id"])

    # Backfill: ensure any pre-existing placeholder user_id has a matching
    # row in the user table before we add FK constraints.
    op.execute(
        sa.text(
            'INSERT INTO "user" '
            "(id, email, name, avatar_url, role, created_at, updated_at) "
            "VALUES ('00000000-0000-0000-0000-000000000001', "
            "'noreply+setup@invalid.howdybox.internal', "
            "'Setup User', '', 'owner', '2024-01-01T00:00:00', '2024-01-01T00:00:00') "
            "ON CONFLICT (id) DO NOTHING"
        )
    )

    # Add FK constraints to existing tables
    with op.batch_alter_table("voipms_account") as batch_op:
        batch_op.create_foreign_key(
            "fk_voipms_account_user_id", "user", ["user_id"], ["id"]
        )

    with op.batch_alter_table("phone") as batch_op:
        batch_op.create_foreign_key("fk_phone_user_id", "user", ["user_id"], ["id"])

    with op.batch_alter_table("wizard_session") as batch_op:
        batch_op.create_foreign_key(
            "fk_wizard_session_user_id", "user", ["user_id"], ["id"]
        )


def downgrade() -> None:
    with op.batch_alter_table("wizard_session") as batch_op:
        batch_op.drop_constraint("fk_wizard_session_user_id", type_="foreignkey")

    with op.batch_alter_table("phone") as batch_op:
        batch_op.drop_constraint("fk_phone_user_id", type_="foreignkey")

    with op.batch_alter_table("voipms_account") as batch_op:
        batch_op.drop_constraint("fk_voipms_account_user_id", type_="foreignkey")

    op.drop_index(op.f("ix_auth_code_user_id"), table_name="auth_code")
    op.drop_index(op.f("ix_auth_code_code"), table_name="auth_code")
    op.drop_table("auth_code")

    op.drop_index(op.f("ix_oauth_account_user_id"), table_name="oauth_account")
    op.drop_table("oauth_account")

    op.drop_index(op.f("ix_user_email"), table_name="user")
    op.drop_table("user")

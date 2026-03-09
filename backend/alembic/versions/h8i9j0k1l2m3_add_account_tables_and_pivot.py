"""add account tables and pivot ownership from user_id to account_id

Revision ID: h8i9j0k1l2m3
Revises: g7h8i9j0k1l2
Create Date: 2026-03-09 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel.sql.sqltypes

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "h8i9j0k1l2m3"
down_revision: str | Sequence[str] | None = "g7h8i9j0k1l2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Create new tables
    op.create_table(
        "account",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "name",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "account_membership",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("joined_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
        sa.UniqueConstraint("account_id", "user_id"),
        sa.UniqueConstraint("user_id"),
    )
    op.create_index(
        "ix_account_membership_account_id",
        "account_membership",
        ["account_id"],
    )
    op.create_index(
        "ix_account_membership_user_id",
        "account_membership",
        ["user_id"],
        unique=True,
    )

    op.create_table(
        "account_invitation",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("invited_by_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "email",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column(
            "status",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column("fulfilled_at", sa.DateTime(), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"]),
        sa.ForeignKeyConstraint(["invited_by_user_id"], ["user.id"]),
    )
    op.create_index(
        "ix_account_invitation_account_id",
        "account_invitation",
        ["account_id"],
    )
    op.create_index(
        "ix_account_invitation_email",
        "account_invitation",
        ["email"],
    )

    # 2. Add account_id columns (nullable initially)
    # voipms_account: add account_id, will drop user_id later
    with op.batch_alter_table("voipms_account") as batch_op:
        batch_op.add_column(sa.Column("account_id", sa.Uuid(), nullable=True))

    # phone: add account_id, will drop user_id later
    with op.batch_alter_table("phone") as batch_op:
        batch_op.add_column(sa.Column("account_id", sa.Uuid(), nullable=True))

    # diagnostic_snapshots: add account_id
    with op.batch_alter_table("diagnostic_snapshots") as batch_op:
        batch_op.add_column(sa.Column("account_id", sa.Uuid(), nullable=True))

    # 3. Data migration: create an Account for each user that has
    #    voipms_account or phone rows, then set account_id columns.
    #
    #    Strategy: For every distinct user_id in voipms_account or
    #    phone, create an Account row and an AccountMembership row.
    #    Then update voipms_account.account_id, phone.account_id,
    #    and diagnostic_snapshots.account_id from the membership.
    #
    #    For users who have only diagnostic_snapshots but no
    #    voipms_account/phone, we still create an account so their
    #    snapshots can be linked.
    conn = op.get_bind()

    # Gather all user_ids that need accounts
    user_ids_result = conn.execute(
        sa.text(
            "SELECT DISTINCT user_id FROM ("
            "  SELECT user_id FROM voipms_account"
            "  UNION"
            "  SELECT user_id FROM phone"
            "  UNION"
            "  SELECT user_id FROM diagnostic_snapshots"
            "    WHERE user_id IS NOT NULL"
            ")"
        )
    )
    user_ids = [row[0] for row in user_ids_result]

    import uuid as _uuid
    from datetime import UTC, datetime

    for user_id in user_ids:
        # Get user email for account name
        user_row = conn.execute(
            sa.text('SELECT email FROM "user" WHERE id = :uid'),
            {"uid": user_id},
        ).first()
        name = "Household"
        if user_row:
            local_part = user_row[0].split("@")[0]
            name = f"{local_part}'s Household"

        # Create Account
        account_id = str(_uuid.uuid4())
        now = datetime.now(UTC).isoformat()
        conn.execute(
            sa.text(
                "INSERT INTO account (id, name, created_at) "
                "VALUES (:id, :name, :created_at)"
            ),
            {"id": account_id, "name": name, "created_at": now},
        )

        # Create AccountMembership
        membership_id = str(_uuid.uuid4())
        conn.execute(
            sa.text(
                "INSERT INTO account_membership "
                "(id, account_id, user_id, joined_at) "
                "VALUES (:id, :account_id, :user_id, :joined_at)"
            ),
            {
                "id": membership_id,
                "account_id": account_id,
                "user_id": user_id,
                "joined_at": now,
            },
        )

        # Update voipms_account
        conn.execute(
            sa.text("UPDATE voipms_account SET account_id = :aid WHERE user_id = :uid"),
            {"aid": account_id, "uid": user_id},
        )

        # Update phone
        conn.execute(
            sa.text("UPDATE phone SET account_id = :aid WHERE user_id = :uid"),
            {"aid": account_id, "uid": user_id},
        )

        # Update diagnostic_snapshots
        conn.execute(
            sa.text(
                "UPDATE diagnostic_snapshots SET account_id = :aid WHERE user_id = :uid"
            ),
            {"aid": account_id, "uid": user_id},
        )

    # 4. Alter columns: drop user_id, make account_id non-nullable,
    #    add indexes/constraints.  Use batch mode for SQLite compat.
    with op.batch_alter_table("voipms_account") as batch_op:
        batch_op.drop_index("ix_voipms_account_user_id")
        batch_op.drop_column("user_id")
        batch_op.alter_column("account_id", nullable=False)
        batch_op.create_index(
            "ix_voipms_account_account_id",
            ["account_id"],
            unique=True,
        )

    with op.batch_alter_table("phone") as batch_op:
        batch_op.drop_index("ix_phone_user_id")
        batch_op.drop_column("user_id")
        batch_op.alter_column("account_id", nullable=False)
        batch_op.create_index("ix_phone_account_id", ["account_id"])

    with op.batch_alter_table("diagnostic_snapshots") as batch_op:
        batch_op.create_foreign_key(
            "fk_diagnostic_snapshots_account_id",
            "account",
            ["account_id"],
            ["id"],
        )


def downgrade() -> None:
    # Reverse: add user_id back, backfill from membership, drop
    # account_id, drop new tables.
    conn = op.get_bind()

    with op.batch_alter_table("diagnostic_snapshots") as batch_op:
        batch_op.drop_constraint(
            "fk_diagnostic_snapshots_account_id",
            type_="foreignkey",
        )
        batch_op.drop_column("account_id")

    with op.batch_alter_table("phone") as batch_op:
        batch_op.drop_index("ix_phone_account_id")
        batch_op.add_column(sa.Column("user_id", sa.Uuid(), nullable=True))

    with op.batch_alter_table("voipms_account") as batch_op:
        batch_op.drop_index("ix_voipms_account_account_id")
        batch_op.add_column(sa.Column("user_id", sa.Uuid(), nullable=True))

    # Backfill user_id from account_membership
    conn.execute(
        sa.text(
            "UPDATE voipms_account SET user_id = ("
            "  SELECT am.user_id FROM account_membership am"
            "  WHERE am.account_id = voipms_account.account_id"
            "  LIMIT 1"
            ")"
        )
    )
    conn.execute(
        sa.text(
            "UPDATE phone SET user_id = ("
            "  SELECT am.user_id FROM account_membership am"
            "  WHERE am.account_id = phone.account_id"
            "  LIMIT 1"
            ")"
        )
    )

    with op.batch_alter_table("voipms_account") as batch_op:
        batch_op.drop_column("account_id")
        batch_op.create_index(
            "ix_voipms_account_user_id",
            ["user_id"],
            unique=True,
        )

    with op.batch_alter_table("phone") as batch_op:
        batch_op.drop_column("account_id")
        batch_op.create_index("ix_phone_user_id", ["user_id"])

    # Drop new tables
    op.drop_index(
        "ix_account_invitation_email",
        table_name="account_invitation",
    )
    op.drop_index(
        "ix_account_invitation_account_id",
        table_name="account_invitation",
    )
    op.drop_table("account_invitation")

    op.drop_index(
        "ix_account_membership_user_id",
        table_name="account_membership",
    )
    op.drop_index(
        "ix_account_membership_account_id",
        table_name="account_membership",
    )
    op.drop_table("account_membership")
    op.drop_table("account")

"""generalize voipms_account → provider_account (discriminator + encrypted JSON)

Replaces the VoIP.ms-specific voipms_account table with a generic provider_account
table (provider discriminator + opaque encrypted-credentials JSON blob). Rows are
migrated by decrypting the api_password and re-encrypting a JSON blob
{"api_username", "api_password"}; provider row ids are reused so the Phone FK
backfill (phone.voipms_account_id → phone.provider_account_id) is an id copy.
Reversible. Requires ENCRYPTION_KEY at run time.

Revision ID: n4o5p6q7r8s9
Revises: m3n4o5p6q7r8
Create Date: 2026-07-01 00:00:00.000000

"""

import json
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from app.encryption import decrypt, encrypt

revision: str = "n4o5p6q7r8s9"
down_revision: str | Sequence[str] | None = "m3n4o5p6q7r8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Create the generic provider_account table.
    op.create_table(
        "provider_account",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("provider_native_id", sa.String(), nullable=False, server_default=""),
        sa.Column("encrypted_credentials", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index(
        "ix_provider_account_account_id", "provider_account", ["account_id"]
    )

    # 2. Migrate credentials: reshape (plaintext username + ciphertext password)
    #    into one encrypted JSON blob. Reuse the same id so the Phone FK is a copy.
    #    Aborts loudly if any row fails to decrypt (never drop a credential).
    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            "SELECT id, account_id, api_username, encrypted_api_password, "
            "voipms_account_id, created_at, updated_at FROM voipms_account"
        )
    ).fetchall()
    for row in rows:
        m = row._mapping
        password = decrypt(m["encrypted_api_password"])
        blob = encrypt(
            json.dumps({"api_username": m["api_username"], "api_password": password})
        )
        bind.execute(
            sa.text(
                "INSERT INTO provider_account "
                "(id, account_id, provider, provider_native_id, "
                " encrypted_credentials, created_at, updated_at) "
                "VALUES (:id, :account_id, 'voipms', :native_id, :creds, "
                " :created_at, :updated_at)"
            ),
            {
                "id": m["id"],
                "account_id": m["account_id"],
                "native_id": m["voipms_account_id"] or "",
                "creds": blob,
                "created_at": m["created_at"],
                "updated_at": m["updated_at"],
            },
        )

    # 3. Repoint the Phone FK (ids are identical, so a direct copy).
    with op.batch_alter_table("phone") as batch_op:
        batch_op.add_column(sa.Column("provider_account_id", sa.Uuid(), nullable=True))
    op.execute(sa.text("UPDATE phone SET provider_account_id = voipms_account_id"))
    with op.batch_alter_table("phone") as batch_op:
        batch_op.create_index("ix_phone_provider_account_id", ["provider_account_id"])
        batch_op.create_foreign_key(
            "fk_phone_provider_account_id",
            "provider_account",
            ["provider_account_id"],
            ["id"],
        )
        batch_op.drop_constraint("fk_phone_voipms_account_id", type_="foreignkey")
        batch_op.drop_index("ix_phone_voipms_account_id")
        batch_op.drop_column("voipms_account_id")

    # 4. Drop the old table.
    op.drop_table("voipms_account")


def downgrade() -> None:
    # 1. Recreate voipms_account (state before this migration: non-unique index).
    op.create_table(
        "voipms_account",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("api_username", sa.String(), nullable=False),
        sa.Column("encrypted_api_password", sa.String(), nullable=False),
        sa.Column("voipms_account_id", sa.String(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_voipms_account_account_id", "voipms_account", ["account_id"])

    # 2. Reverse the credential reshape for the voipms rows.
    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            "SELECT id, account_id, provider_native_id, encrypted_credentials, "
            "created_at, updated_at FROM provider_account WHERE provider = 'voipms'"
        )
    ).fetchall()
    for row in rows:
        m = row._mapping
        creds = json.loads(decrypt(m["encrypted_credentials"]))
        bind.execute(
            sa.text(
                "INSERT INTO voipms_account "
                "(id, account_id, api_username, encrypted_api_password, "
                " voipms_account_id, created_at, updated_at) "
                "VALUES (:id, :account_id, :username, :password, "
                " :native_id, :created_at, :updated_at)"
            ),
            {
                "id": m["id"],
                "account_id": m["account_id"],
                "username": creds["api_username"],
                "password": encrypt(creds["api_password"]),
                "native_id": m["provider_native_id"],
                "created_at": m["created_at"],
                "updated_at": m["updated_at"],
            },
        )

    # 3. Restore the Phone FK.
    with op.batch_alter_table("phone") as batch_op:
        batch_op.add_column(sa.Column("voipms_account_id", sa.Uuid(), nullable=True))
    op.execute(sa.text("UPDATE phone SET voipms_account_id = provider_account_id"))
    with op.batch_alter_table("phone") as batch_op:
        batch_op.create_index("ix_phone_voipms_account_id", ["voipms_account_id"])
        batch_op.create_foreign_key(
            "fk_phone_voipms_account_id",
            "voipms_account",
            ["voipms_account_id"],
            ["id"],
        )
        batch_op.drop_constraint("fk_phone_provider_account_id", type_="foreignkey")
        batch_op.drop_index("ix_phone_provider_account_id")
        batch_op.drop_column("provider_account_id")

    op.drop_table("provider_account")

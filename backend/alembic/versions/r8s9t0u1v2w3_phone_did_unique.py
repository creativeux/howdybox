"""make phone.did unique (PR #40 review)

A number has one owner. Line adoption runs on a GET with check-then-insert,
so two concurrent requests could both record the same DID; the unique index
lets the losing insert fail (and roll back to its savepoint) instead.

Precheck (never guesses — WS1's rule): if any DID already has more than one
``phone`` row the migration aborts, naming the row ids, before any write. No
data is changed; the operator resolves the duplicates and re-runs.

Additive and safe while the previous release still serves: the old code never
creates a duplicate DID except in the adoption race this closes.

Reversible: downgrade restores the plain (non-unique) ``ix_phone_did``.

Revision ID: r8s9t0u1v2w3
Revises: q7r8s9t0u1v2
Create Date: 2026-11-30 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "r8s9t0u1v2w3"
down_revision: str | Sequence[str] | None = "q7r8s9t0u1v2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


class DuplicatePhoneDidError(RuntimeError):
    """Some DID has more than one ``phone`` row; uniqueness cannot be added."""


def _assert_no_duplicate_dids(bind: sa.Connection) -> None:
    rows = bind.execute(
        sa.text(
            "SELECT id FROM phone WHERE did IN "
            "(SELECT did FROM phone GROUP BY did HAVING COUNT(*) > 1) "
            "ORDER BY did, id"
        )
    ).fetchall()
    if rows:
        # Row ids only: a DID is a phone number (PII) and stays out of logs.
        ids = ", ".join(str(r[0]) for r in rows)
        raise DuplicatePhoneDidError(
            "phone.did uniqueness migration aborted: these phone rows share a "
            f"number with another row: {ids}. Keep one row per number (the "
            "household that owns it) and re-run. Nothing was changed."
        )


def upgrade() -> None:
    _assert_no_duplicate_dids(op.get_bind())
    with op.batch_alter_table("phone") as batch_op:
        batch_op.drop_index("ix_phone_did")
        batch_op.create_index("ix_phone_did", ["did"], unique=True)


def downgrade() -> None:
    with op.batch_alter_table("phone") as batch_op:
        batch_op.drop_index("ix_phone_did")
        batch_op.create_index("ix_phone_did", ["did"], unique=False)

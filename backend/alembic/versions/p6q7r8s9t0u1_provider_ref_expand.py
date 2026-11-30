"""provider_ref columns, expand step (WS8a)

Adds ``provider_ref`` to ``allowed_contact`` and ``phone_schedule`` and copies
the legacy ``voipms_filtering_id`` / ``voipms_tc_id`` values into it. The
legacy columns stay: the hosted deployment runs migrations while the previous
release is still serving (Railway ``preDeployCommand``), so a single
``RENAME`` would break that release for the length of the deploy. The code of
this release keeps reading the legacy column and mirrors every write into
``provider_ref`` (see ``app/models/parental_controls.py``). The next release
re-copies and switches; the one after drops the legacy columns.

Reversible: downgrade drops ``provider_ref``. Nothing is copied back: in this
release the legacy column is the authoritative one (rows the previous release
wrote during the deploy window exist only there), so its data is intact.

Revision ID: p6q7r8s9t0u1
Revises: o5p6q7r8s9t0
Create Date: 2026-11-30 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel

from alembic import op

revision: str = "p6q7r8s9t0u1"
down_revision: str | Sequence[str] | None = "o5p6q7r8s9t0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# table → legacy provider-named column
_LEGACY = {
    "allowed_contact": "voipms_filtering_id",
    "phone_schedule": "voipms_tc_id",
}


def upgrade() -> None:
    for table, legacy in _LEGACY.items():
        with op.batch_alter_table(table) as batch_op:
            batch_op.add_column(
                sa.Column(
                    "provider_ref",
                    sqlmodel.sql.sqltypes.AutoString(),
                    nullable=False,
                    server_default="",
                )
            )
        op.execute(sa.text(f"UPDATE {table} SET provider_ref = {legacy}"))


def downgrade() -> None:
    for table in _LEGACY:
        with op.batch_alter_table(table) as batch_op:
            batch_op.drop_column("provider_ref")

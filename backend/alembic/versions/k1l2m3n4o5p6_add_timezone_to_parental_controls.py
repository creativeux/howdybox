"""add timezone to parental_controls

Adds a per-line IANA timezone used to convert schedule windows to VoIP.ms's
reference clock (US Eastern) before pushing time conditions. Resolves CD-006.

Revision ID: k1l2m3n4o5p6
Revises: j0k1l2m3n4o5
Create Date: 2026-06-27 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel.sql.sqltypes

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "k1l2m3n4o5p6"
down_revision: str | Sequence[str] | None = "j0k1l2m3n4o5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# One-time fixup for the original production line (Denver / Mountain time).
# A no-op on any database that does not have this DID (e.g. fresh self-hosted
# installs), where the Eastern server_default applies instead.
_ORIGINAL_MOUNTAIN_DID = "7207221131"


def upgrade() -> None:
    """Add timezone column (default US Eastern = identity conversion)."""
    op.add_column(
        "parental_controls",
        sa.Column(
            "timezone",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
            server_default="America/New_York",
        ),
    )
    op.execute(
        "UPDATE parental_controls SET timezone = 'America/Denver' "
        f"WHERE did = '{_ORIGINAL_MOUNTAIN_DID}'"
    )


def downgrade() -> None:
    """Drop the timezone column."""
    op.drop_column("parental_controls", "timezone")

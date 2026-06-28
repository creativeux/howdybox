"""reset allowed_contact.emergency to false

The prior revision (l2m3n4o5p6q7) backfilled every existing allowed contact to
`emergency = true`. That default is wrong: contacts should be regular allowed
contacts (subject to the schedule) and only be upgraded to emergency via the
explicit per-contact toggle. This data-only revision resets all rows to false
so environments that already applied the bad backfill are corrected on deploy.

The emergency feature is unreleased, so no legitimate `emergency = true` values
exist yet; a blanket reset is safe. On environments that never ran the backfill
this is a no-op.

Revision ID: m3n4o5p6q7r8
Revises: l2m3n4o5p6q7
Create Date: 2026-06-28 13:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "m3n4o5p6q7r8"
down_revision: str | Sequence[str] | None = "l2m3n4o5p6q7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Reset every allowed contact to regular (non-emergency)."""
    op.execute("UPDATE allowed_contact SET emergency = false")


def downgrade() -> None:
    """No-op: prior per-row emergency values are not recoverable."""

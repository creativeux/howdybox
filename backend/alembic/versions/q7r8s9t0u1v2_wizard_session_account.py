"""account-scope wizard sessions (WS6 review)

A wizard session belonged to a *user*; it now also belongs to the household
(``account_id``, indexed, no FK — like WS1's per-DID tables). A user who
started the wizard in one household and then joined another must never see
or act on the first household's session (its sub-account, SIP password,
cancel → delete sub-account).

Backfill (never guesses — WS1's rule):

1. the session's ``phone_id`` → ``phone.account_id``;
2. the database's **sole** ``account`` row (self-host);
3. otherwise the user's ``account_membership`` (a user has at most one) —
   but that is the user's *current* household, which may not be the one the
   session was started in (the user may have moved since). Such a session is
   attributed there only to keep the column non-null and is **deactivated**,
   so it can never be resumed in the wrong household;
4. otherwise abort, naming the session ids, before any write.

Reversible: downgrade drops the column and its index.

Revision ID: q7r8s9t0u1v2
Revises: p6q7r8s9t0u1
Create Date: 2026-11-30 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "q7r8s9t0u1v2"
down_revision: str | Sequence[str] | None = "p6q7r8s9t0u1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


class WizardSessionBackfillError(RuntimeError):
    """A wizard session cannot be attributed to an account unambiguously."""


def _resolve_owners(
    bind: sa.Connection,
) -> tuple[dict[object, object], set[object]]:
    """Map every wizard session id to an account id (values kept exactly as
    the database returns them), plus the sessions to deactivate because
    their household could not be established."""
    sessions = bind.execute(
        sa.text("SELECT id, user_id, phone_id FROM wizard_session")
    ).fetchall()
    if not sessions:
        return {}, set()
    phone_accounts = dict(
        bind.execute(sa.text("SELECT id, account_id FROM phone")).fetchall()
    )
    memberships = dict(
        bind.execute(
            sa.text("SELECT user_id, account_id FROM account_membership")
        ).fetchall()
    )
    accounts = [r[0] for r in bind.execute(sa.text("SELECT id FROM account"))]

    owners: dict[object, object] = {}
    unattributed: set[object] = set()
    orphans: list[str] = []
    for session_id, user_id, phone_id in sessions:
        if phone_id is not None and phone_id in phone_accounts:
            owners[session_id] = phone_accounts[phone_id]
        elif len(accounts) == 1:
            owners[session_id] = accounts[0]
        elif user_id in memberships:
            owners[session_id] = memberships[user_id]
            unattributed.add(session_id)
        else:
            orphans.append(str(session_id))
    if orphans:
        raise WizardSessionBackfillError(
            "Wizard-session migration aborted: these sessions have no phone, "
            f"no user membership, and the database has {len(accounts)} "
            f"accounts, so their household cannot be determined: "
            f"{', '.join(sorted(orphans))}. Delete the stale sessions and re-run."
        )
    return owners, unattributed


def upgrade() -> None:
    bind = op.get_bind()
    # Resolve before any schema change: an abort leaves the database untouched.
    owners, unattributed = _resolve_owners(bind)

    with op.batch_alter_table("wizard_session") as batch_op:
        batch_op.add_column(sa.Column("account_id", sa.Uuid(), nullable=True))

    for session_id, account_id in owners.items():
        bind.execute(
            sa.text("UPDATE wizard_session SET account_id = :aid WHERE id = :sid"),
            {"aid": account_id, "sid": session_id},
        )
    for session_id in unattributed:
        bind.execute(
            sa.text("UPDATE wizard_session SET is_active = :f WHERE id = :sid"),
            {"f": False, "sid": session_id},
        )

    with op.batch_alter_table("wizard_session") as batch_op:
        batch_op.alter_column("account_id", existing_type=sa.Uuid(), nullable=False)
        batch_op.create_index("ix_wizard_session_account_id", ["account_id"])


def downgrade() -> None:
    with op.batch_alter_table("wizard_session") as batch_op:
        batch_op.drop_index("ix_wizard_session_account_id")
        batch_op.drop_column("account_id")

"""account-scope the per-DID tables (WS1 tenancy hardening)

Adds an indexed, non-FK ``account_id`` to ``parental_controls``,
``allowed_contact`` and ``phone_schedule`` and backfills it, in order of
preference:

1. ``phone.did`` join → ``phone.account_id``;
2. no matching ``phone``: the database's **sole** ``account`` row (self-host);
3. otherwise abort, naming the orphan DIDs. Never guesses.

It also backfills a ``phone`` row for every ``parental_controls`` DID that has
none (legacy pre-wizard lines), so the ownership hard-fail in
``get_voipms_client_for_phone`` keeps those lines working. Only derivable
values are written: ``did``, ``account_id``, ``sub_account_name`` (the
sub-account *name* that ``parental_controls.sub_account_id`` holds) and
``provider_account_id`` when the account has exactly one VoIP.ms
``provider_account`` (else NULL). ``billing_type`` was never recorded for
legacy lines, so it becomes nullable and stays NULL on backfilled rows — which
also marks them for the downgrade. All other columns take the model defaults
the wizard itself starts a phone with.

Reversible: downgrade deletes the backfilled phone rows, restores
``phone.billing_type`` NOT NULL and drops the three ``account_id`` columns.

Revision ID: o5p6q7r8s9t0
Revises: n4o5p6q7r8s9
Create Date: 2026-11-30 00:00:00.000000

"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa

from alembic import op

revision: str = "o5p6q7r8s9t0"
down_revision: str | Sequence[str] | None = "n4o5p6q7r8s9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = ("parental_controls", "allowed_contact", "phone_schedule")


class TenancyBackfillError(RuntimeError):
    """The backfill cannot attribute existing rows to an account unambiguously."""


def _resolve_did_owners(bind: sa.Connection) -> dict[str, object]:
    """Map every DID in the per-DID tables to its owning account id.

    Account ids are kept exactly as the database returns them (native UUID on
    PostgreSQL, string on SQLite) and written back unchanged, so the backfilled
    values compare equal to the source rows. Raises ``TenancyBackfillError``
    before any write when a DID's owner is ambiguous.
    """
    dids: set[str] = set()
    for table in _TABLES:
        dids.update(
            r[0] for r in bind.execute(sa.text(f"SELECT DISTINCT did FROM {table}"))
        )
    if not dids:
        return {}

    phone_owners: dict[str, set[object]] = {}
    for did, account_id in bind.execute(sa.text("SELECT did, account_id FROM phone")):
        phone_owners.setdefault(did, set()).add(account_id)

    ambiguous = sorted(d for d in dids if len(phone_owners.get(d, ())) > 1)
    if ambiguous:
        raise TenancyBackfillError(
            "WS1 tenancy migration aborted: these DIDs have phone rows in more "
            f"than one account, so their owner is ambiguous: {', '.join(ambiguous)}"
        )

    owners = {d: next(iter(phone_owners[d])) for d in dids if d in phone_owners}
    orphans = sorted(dids - owners.keys())
    if orphans:
        accounts = [r[0] for r in bind.execute(sa.text("SELECT id FROM account"))]
        if len(accounts) != 1:
            raise TenancyBackfillError(
                "WS1 tenancy migration aborted: these DIDs have no phone row and "
                f"the database has {len(accounts)} accounts, so their owner "
                f"cannot be determined: {', '.join(orphans)}. Create a phone row "
                "for each (or delete the stale rows) and re-run the migration."
            )
        owners.update(dict.fromkeys(orphans, accounts[0]))
    return owners


def _backfill_phone_rows(bind: sa.Connection, owners: dict[str, object]) -> None:
    """Create a phone row for each parental_controls DID that has none."""
    phone_dids = {r[0] for r in bind.execute(sa.text("SELECT did FROM phone"))}
    rows = bind.execute(
        sa.text("SELECT did, sub_account_id FROM parental_controls")
    ).fetchall()
    now = datetime.now(UTC).replace(tzinfo=None)  # naive UTC, like other rows
    for did, sub_account_name in rows:
        if did in phone_dids:
            continue
        account_id = owners[did]
        provider_accounts = bind.execute(
            sa.text(
                "SELECT id FROM provider_account "
                "WHERE account_id = :aid AND provider = 'voipms'"
            ),
            {"aid": account_id},
        ).fetchall()
        provider_account_id = (
            provider_accounts[0][0] if len(provider_accounts) == 1 else None
        )
        bind.execute(
            sa.text(
                "INSERT INTO phone (id, account_id, provider_account_id, did, "
                "friendly_name, sub_account_id, sub_account_name, "
                "encrypted_sub_account_password, pop_server, billing_type, "
                "status, e911_configured, created_at, updated_at) VALUES "
                "(:id, :aid, :pa, :did, '', '', :sub, '', '', NULL, "
                "'provisioning', :false, :now, :now)"
            ).bindparams(
                sa.bindparam("id", type_=sa.Uuid()),
                sa.bindparam("false", type_=sa.Boolean()),
                sa.bindparam("now", type_=sa.DateTime()),
            ),
            {
                "id": uuid.uuid4(),
                "aid": account_id,
                "pa": provider_account_id,
                "did": did,
                "sub": sub_account_name or "",
                "false": False,
                "now": now,
            },
        )


def upgrade() -> None:
    bind = op.get_bind()
    # Validate and resolve before any schema change, so an abort leaves the
    # database untouched even on backends without transactional DDL.
    owners = _resolve_did_owners(bind)

    with op.batch_alter_table("phone") as batch_op:
        batch_op.alter_column("billing_type", existing_type=sa.String(), nullable=True)

    for table in _TABLES:
        with op.batch_alter_table(table) as batch_op:
            batch_op.add_column(sa.Column("account_id", sa.Uuid(), nullable=True))

    _backfill_phone_rows(bind, owners)

    for table in _TABLES:
        for did, account_id in owners.items():
            bind.execute(
                sa.text(f"UPDATE {table} SET account_id = :aid WHERE did = :did"),
                {"aid": account_id, "did": did},
            )
        with op.batch_alter_table(table) as batch_op:
            batch_op.alter_column("account_id", existing_type=sa.Uuid(), nullable=False)
            batch_op.create_index(f"ix_{table}_account_id", ["account_id"])


def downgrade() -> None:
    for table in _TABLES:
        with op.batch_alter_table(table) as batch_op:
            batch_op.drop_index(f"ix_{table}_account_id")
            batch_op.drop_column("account_id")

    # Backfilled legacy phone rows are the only ones without a billing type.
    op.execute(sa.text("DELETE FROM phone WHERE billing_type IS NULL"))
    with op.batch_alter_table("phone") as batch_op:
        batch_op.alter_column("billing_type", existing_type=sa.String(), nullable=False)

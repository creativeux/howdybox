"""Round-trip tests for the WS1 tenancy migration (account-scoped per-DID tables).

Seeds a realistic legacy self-host database at the pre-migration revision —
one household, one VoIP.ms provider account, a wizard-created line with a
``phone`` row, and a pre-wizard line whose DID has parental controls, contacts
and schedules but **no** ``phone`` row — then upgrades, asserts the backfill
and the account scoping, downgrades and asserts the original shape.
"""

import uuid
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlmodel import Session

from alembic import command
from app.models.wizard import Phone
from app.repositories.parental_controls import ParentalControlsRepository
from app.repositories.phone import PhoneRepository

BACKEND = Path(__file__).resolve().parents[1]
PRE = "n4o5p6q7r8s9"  # head before this migration
POST = "o5p6q7r8s9t0"
NOW = "2026-01-01 00:00:00"
TABLES = ("parental_controls", "allowed_contact", "phone_schedule")

WIZARD_DID = "3035551234"
LEGACY_DID = "3035550142"  # pre-wizard line: controls but no phone row


def _cfg(db_url, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "database_url", db_url)
    cfg = Config()
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    return cfg


def _hex() -> str:
    # SQLAlchemy's Uuid type stores 32-char hex on SQLite; seed the same way the
    # ORM would have written a real self-host database.
    return uuid.uuid4().hex


def _seed_account(conn, account_id: str, name: str = "Home") -> None:
    conn.execute(
        text("INSERT INTO account (id, name, created_at) VALUES (:id, :n, :now)"),
        {"id": account_id, "n": name, "now": NOW},
    )


def _seed_provider_account(conn, account_id: str) -> str:
    pa_id = _hex()
    conn.execute(
        text(
            "INSERT INTO provider_account (id, account_id, provider, "
            "provider_native_id, encrypted_credentials, created_at, updated_at) "
            "VALUES (:id, :aid, 'voipms', '100000', 'opaque', :now, :now)"
        ),
        {"id": pa_id, "aid": account_id, "now": NOW},
    )
    return pa_id


def _seed_phone(conn, account_id: str, did: str, pa_id: str | None) -> str:
    phone_id = _hex()
    conn.execute(
        text(
            "INSERT INTO phone (id, account_id, provider_account_id, did, "
            "friendly_name, sub_account_id, sub_account_name, "
            "encrypted_sub_account_password, pop_server, billing_type, status, "
            "e911_configured, created_at, updated_at) VALUES "
            "(:id, :aid, :pa, :did, 'Kitchen', '200001', '100000_phone0001', "
            "'enc', 'denver.voip.ms', 'per_minute', 'active', TRUE, :now, :now)"
        ),
        {"id": phone_id, "aid": account_id, "pa": pa_id, "did": did, "now": NOW},
    )
    return phone_id


def _seed_did_rows(conn, did: str, sub_account: str) -> None:
    conn.execute(
        text(
            "INSERT INTO parental_controls (id, did, sub_account_id, voicemail_id, "
            "enabled, lock_international, created_at, updated_at, "
            "after_hours_action, allow_all_callers, timezone) VALUES "
            "(:id, :did, :sub, '101', TRUE, TRUE, :now, :now, 'voicemail', FALSE, "
            "'America/Denver')"
        ),
        {"id": _hex(), "did": did, "sub": sub_account, "now": NOW},
    )
    for number, name in (("5559876543", "Grandma"), ("5551112222", "Dad")):
        conn.execute(
            text(
                "INSERT INTO allowed_contact (id, did, phone_number, display_name, "
                "voipms_filtering_id, created_at, emergency) VALUES "
                "(:id, :did, :num, :name, '42', :now, FALSE)"
            ),
            {"id": _hex(), "did": did, "num": number, "name": name, "now": NOW},
        )
    for stype in ("WEEKDAY", "WEEKEND"):
        conn.execute(
            text(
                "INSERT INTO phone_schedule (id, did, schedule_type, active_start, "
                "active_end, voipms_tc_id, created_at, updated_at) VALUES "
                "(:id, :did, :st, '07:00:00.000000', '20:00:00.000000', '9', "
                ":now, :now)"
            ),
            {"id": _hex(), "did": did, "st": stype, "now": NOW},
        )


def _account_ids(conn, table: str) -> dict[str, set[str]]:
    rows = conn.execute(text(f"SELECT did, account_id FROM {table}")).fetchall()
    out: dict[str, set[str]] = {}
    for did, aid in rows:
        out.setdefault(did, set()).add(aid)
    return out


def test_round_trip_legacy_self_host(tmp_path, monkeypatch):
    db_url = f"sqlite:///{tmp_path / 'mig.db'}"
    cfg = _cfg(db_url, monkeypatch)
    command.upgrade(cfg, PRE)

    engine = create_engine(db_url)
    acct = _hex()
    with engine.begin() as conn:
        _seed_account(conn, acct)
        pa_id = _seed_provider_account(conn, acct)
        wizard_phone = _seed_phone(conn, acct, WIZARD_DID, pa_id)
        _seed_did_rows(conn, WIZARD_DID, "100000_phone0001")
        _seed_did_rows(conn, LEGACY_DID, "100000_kids")

    with engine.connect() as conn:
        before = {
            t: conn.execute(text(f"SELECT * FROM {t} ORDER BY id")).fetchall()
            for t in TABLES
        }

    # --- upgrade ---
    command.upgrade(cfg, POST)
    with engine.connect() as conn:
        for table in TABLES:
            assert _account_ids(conn, table) == {
                WIZARD_DID: {acct},
                LEGACY_DID: {acct},
            }
        phones = conn.execute(
            text(
                "SELECT id, account_id, provider_account_id, sub_account_id, "
                "sub_account_name, billing_type, status, e911_configured, "
                "friendly_name FROM phone WHERE did = :did"
            ),
            {"did": LEGACY_DID},
        ).fetchall()
        assert len(phones) == 1
        legacy = phones[0]._mapping
        assert legacy["account_id"] == acct
        assert legacy["provider_account_id"] == pa_id  # sole provider account
        assert legacy["sub_account_name"] == "100000_kids"
        assert legacy["sub_account_id"] == ""  # numeric id not derivable
        assert legacy["billing_type"] is None  # never fabricated
        assert legacy["status"] == "provisioning"
        assert legacy["e911_configured"] == 0
        assert legacy["friendly_name"] == ""
        # The wizard line is untouched and not duplicated.
        assert conn.execute(
            text("SELECT id FROM phone WHERE did = :did"), {"did": WIZARD_DID}
        ).fetchall() == [(wizard_phone,)]
        for table in TABLES:
            assert not conn.execute(
                text(f"SELECT 1 FROM {table} WHERE account_id IS NULL")
            ).fetchall()

    inspector = inspect(engine)
    for table in TABLES:
        cols = {c["name"]: c for c in inspector.get_columns(table)}
        assert cols["account_id"]["nullable"] is False
        assert f"ix_{table}_account_id" in {
            i["name"] for i in inspector.get_indexes(table)
        }

    # Scoping through the real repositories: the owner sees its rows (legacy
    # DID included), another account sees nothing. The ORM models are the
    # current code's, so bring the schema to head first (WS8a's provider_ref
    # expand revision follows this one); the downgrade below passes back
    # through it.
    command.upgrade(cfg, "head")
    acct_uuid = uuid.UUID(acct)
    other = uuid.uuid4()
    with Session(engine) as session:
        repo = ParentalControlsRepository(session, acct_uuid)
        controls = repo.get_controls(LEGACY_DID)
        assert controls is not None
        assert controls.timezone == "America/Denver"
        assert len(repo.get_contacts(LEGACY_DID)) == 2
        assert len(repo.get_schedules(LEGACY_DID)) == 2
        foreign = ParentalControlsRepository(session, other)
        assert foreign.get_controls(LEGACY_DID) is None
        assert foreign.get_contacts(LEGACY_DID) == []
        assert foreign.get_schedules(LEGACY_DID) == []

        backfilled = PhoneRepository(session).get_by_did(LEGACY_DID, acct_uuid)
        assert isinstance(backfilled, Phone)
        assert backfilled.billing_type is None
        assert PhoneRepository(session).get_by_did(LEGACY_DID, other) is None
        assert (
            PhoneRepository(session).get_by_sub_account("100000_kids", acct_uuid)
            is not None
        )

    # --- downgrade ---
    command.downgrade(cfg, PRE)
    inspector = inspect(engine)
    for table in TABLES:
        assert "account_id" not in {c["name"] for c in inspector.get_columns(table)}
    phone_cols = {c["name"]: c for c in inspector.get_columns("phone")}
    assert phone_cols["billing_type"]["nullable"] is False
    with engine.connect() as conn:
        assert conn.execute(text("SELECT id FROM phone")).fetchall() == [
            (wizard_phone,)
        ]
        after = {
            t: conn.execute(text(f"SELECT * FROM {t} ORDER BY id")).fetchall()
            for t in TABLES
        }
    assert after == before


def test_orphan_did_with_multiple_accounts_aborts(tmp_path, monkeypatch):
    db_url = f"sqlite:///{tmp_path / 'multi.db'}"
    cfg = _cfg(db_url, monkeypatch)
    command.upgrade(cfg, PRE)

    engine = create_engine(db_url)
    acct_a, acct_b = _hex(), _hex()
    with engine.begin() as conn:
        _seed_account(conn, acct_a, "A")
        _seed_account(conn, acct_b, "B")
        _seed_phone(conn, acct_a, WIZARD_DID, None)
        _seed_did_rows(conn, WIZARD_DID, "100000_phone0001")
        _seed_did_rows(conn, LEGACY_DID, "100000_kids")  # orphan

    with pytest.raises(RuntimeError, match=LEGACY_DID):
        command.upgrade(cfg, POST)

    # Aborted before any change: still at PRE, no columns, no phone backfill.
    with engine.connect() as conn:
        assert (
            conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
            == PRE
        )
        assert conn.execute(text("SELECT count(*) FROM phone")).scalar() == 1
    for table in TABLES:
        assert "account_id" not in {
            c["name"] for c in inspect(engine).get_columns(table)
        }


def test_did_with_phone_rows_in_two_accounts_aborts(tmp_path, monkeypatch):
    db_url = f"sqlite:///{tmp_path / 'ambiguous.db'}"
    cfg = _cfg(db_url, monkeypatch)
    command.upgrade(cfg, PRE)

    engine = create_engine(db_url)
    acct_a, acct_b = _hex(), _hex()
    with engine.begin() as conn:
        _seed_account(conn, acct_a, "A")
        _seed_account(conn, acct_b, "B")
        _seed_phone(conn, acct_a, WIZARD_DID, None)
        _seed_phone(conn, acct_b, WIZARD_DID, None)
        _seed_did_rows(conn, WIZARD_DID, "100000_phone0001")

    with pytest.raises(RuntimeError, match=WIZARD_DID):
        command.upgrade(cfg, POST)


def test_multiple_accounts_without_orphans_upgrades(tmp_path, monkeypatch):
    """Multi-account is fine when every DID resolves through a phone row."""
    db_url = f"sqlite:///{tmp_path / 'multi_ok.db'}"
    cfg = _cfg(db_url, monkeypatch)
    command.upgrade(cfg, PRE)

    engine = create_engine(db_url)
    acct_a, acct_b = _hex(), _hex()
    with engine.begin() as conn:
        _seed_account(conn, acct_a, "A")
        _seed_account(conn, acct_b, "B")
        _seed_phone(conn, acct_a, WIZARD_DID, None)
        _seed_phone(conn, acct_b, LEGACY_DID, None)
        _seed_did_rows(conn, WIZARD_DID, "a_sub")
        _seed_did_rows(conn, LEGACY_DID, "b_sub")

    command.upgrade(cfg, POST)
    with engine.connect() as conn:
        for table in TABLES:
            assert _account_ids(conn, table) == {
                WIZARD_DID: {acct_a},
                LEGACY_DID: {acct_b},
            }
        assert conn.execute(text("SELECT count(*) FROM phone")).scalar() == 2


def test_orphan_without_single_provider_account_gets_null_fk(tmp_path, monkeypatch):
    db_url = f"sqlite:///{tmp_path / 'two_pa.db'}"
    cfg = _cfg(db_url, monkeypatch)
    command.upgrade(cfg, PRE)

    engine = create_engine(db_url)
    acct = _hex()
    with engine.begin() as conn:
        _seed_account(conn, acct)
        _seed_provider_account(conn, acct)
        _seed_provider_account(conn, acct)
        _seed_did_rows(conn, LEGACY_DID, "100000_kids")

    command.upgrade(cfg, POST)
    with engine.connect() as conn:
        pa = conn.execute(
            text("SELECT provider_account_id FROM phone WHERE did = :did"),
            {"did": LEGACY_DID},
        ).scalar()
    assert pa is None  # ambiguous → NULL; account-level creds resolve at runtime


def test_upgrade_head_on_empty_db_is_noop(tmp_path, monkeypatch):
    db_url = f"sqlite:///{tmp_path / 'empty.db'}"
    cfg = _cfg(db_url, monkeypatch)
    command.upgrade(cfg, "head")

    engine = create_engine(db_url)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM phone")).scalar() == 0
    for table in TABLES:
        assert "account_id" in {c["name"] for c in inspect(engine).get_columns(table)}
    command.downgrade(cfg, PRE)

"""PR #40 review: ``phone.did`` unique (revision r8s9t0u1v2w3).

Aborts (naming row ids, before any write) when duplicates exist; otherwise
swaps the plain ``ix_phone_did`` for a unique one. Reversible.
"""

import uuid
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from alembic import command

BACKEND = Path(__file__).resolve().parents[1]
PRE = "q7r8s9t0u1v2"
POST = "r8s9t0u1v2w3"
NOW = "2026-01-01 00:00:00"
DID = "3035550001"


def _cfg(db_url, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "database_url", db_url)
    cfg = Config()
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    return cfg


def _account(conn) -> str:
    aid = uuid.uuid4().hex
    conn.execute(
        text("INSERT INTO account (id, name, created_at) VALUES (:id, 'h', :now)"),
        {"id": aid, "now": NOW},
    )
    return aid


def _phone(conn, account_id: str, did: str = DID) -> str:
    pid = uuid.uuid4().hex
    conn.execute(
        text(
            "INSERT INTO phone (id, account_id, did, friendly_name, sub_account_id, "
            "sub_account_name, encrypted_sub_account_password, pop_server, "
            "billing_type, status, e911_configured, created_at, updated_at) VALUES "
            "(:id, :a, :did, '', '', '', '', '', 'per_minute', 'active', 0, "
            ":now, :now)"
        ),
        {"id": pid, "a": account_id, "did": did, "now": NOW},
    )
    return pid


def _did_index_unique(engine) -> bool:
    (ix,) = [
        i for i in inspect(engine).get_indexes("phone") if i["name"] == "ix_phone_did"
    ]
    return bool(ix["unique"])


def test_upgrade_makes_did_unique_and_downgrade_restores_plain_index(
    tmp_path, monkeypatch
):
    db_url = f"sqlite:///{tmp_path / 'did.db'}"
    cfg = _cfg(db_url, monkeypatch)
    command.upgrade(cfg, PRE)
    engine = create_engine(db_url)
    with engine.begin() as conn:
        acct = _account(conn)
        _phone(conn, acct)
        _phone(conn, acct, "3035550002")
    assert _did_index_unique(engine) is False

    command.upgrade(cfg, POST)
    assert _did_index_unique(engine) is True
    with pytest.raises(IntegrityError), engine.begin() as conn:
        _phone(conn, acct)

    command.downgrade(cfg, PRE)
    assert _did_index_unique(engine) is False
    with engine.begin() as conn:
        _phone(conn, acct)  # plain index again: duplicates allowed


def test_duplicate_dids_abort_before_any_write(tmp_path, monkeypatch):
    db_url = f"sqlite:///{tmp_path / 'did.db'}"
    cfg = _cfg(db_url, monkeypatch)
    command.upgrade(cfg, PRE)
    engine = create_engine(db_url)
    with engine.begin() as conn:
        first = _phone(conn, _account(conn))
        second = _phone(conn, _account(conn))
    with pytest.raises(RuntimeError, match="Nothing was changed") as info:
        command.upgrade(cfg, POST)
    assert first in str(info.value) and second in str(info.value)
    assert DID not in str(info.value)  # no phone numbers in the message
    assert _did_index_unique(engine) is False
    with engine.connect() as conn:
        count = conn.execute(text("SELECT COUNT(*) FROM phone")).scalar_one()
        version = conn.execute(text("SELECT version_num FROM alembic_version"))
        assert count == 2
        assert version.scalar_one() == PRE

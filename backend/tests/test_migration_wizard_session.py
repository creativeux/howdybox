"""WS6 review: wizard sessions account-scoped (revision q7r8s9t0u1v2).

Backfill order: the session's phone → the user's membership → the sole
account → abort (naming the sessions, before any write). Reversible.
"""

import uuid
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from alembic import command

BACKEND = Path(__file__).resolve().parents[1]
PRE = "p6q7r8s9t0u1"
POST = "q7r8s9t0u1v2"
NOW = "2026-01-01 00:00:00"


def _cfg(db_url, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "database_url", db_url)
    cfg = Config()
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    return cfg


def _account(conn, name: str) -> str:
    aid = uuid.uuid4().hex
    conn.execute(
        text("INSERT INTO account (id, name, created_at) VALUES (:id, :n, :now)"),
        {"id": aid, "n": name, "now": NOW},
    )
    return aid


def _member(conn, account_id: str, user_id: str) -> None:
    conn.execute(
        text(
            "INSERT INTO account_membership (id, account_id, user_id, joined_at) "
            "VALUES (:id, :a, :u, :now)"
        ),
        {"id": uuid.uuid4().hex, "a": account_id, "u": user_id, "now": NOW},
    )


def _phone(conn, account_id: str) -> str:
    pid = uuid.uuid4().hex
    conn.execute(
        text(
            "INSERT INTO phone (id, account_id, did, friendly_name, sub_account_id, "
            "sub_account_name, encrypted_sub_account_password, pop_server, "
            "billing_type, status, e911_configured, created_at, updated_at) VALUES "
            "(:id, :a, '3035550001', '', '', '', '', '', 'per_minute', 'active', 0, "
            ":now, :now)"
        ),
        {"id": pid, "a": account_id, "now": NOW},
    )
    return pid


def _session(conn, user_id: str, phone_id: str | None = None) -> str:
    sid = uuid.uuid4().hex
    conn.execute(
        text(
            "INSERT INTO wizard_session (id, user_id, path, current_step, phone_id, "
            "step_data, is_active, created_at, updated_at) VALUES "
            "(:id, :u, 'full', 'welcome', :p, '{}', 1, :now, :now)"
        ),
        {"id": sid, "u": user_id, "p": phone_id, "now": NOW},
    )
    return sid


def _owner(engine, session_id: str) -> str:
    with engine.connect() as conn:
        return conn.execute(
            text("SELECT account_id FROM wizard_session WHERE id = :id"),
            {"id": session_id},
        ).scalar_one()


def _active(engine, session_id: str) -> bool:
    with engine.connect() as conn:
        return bool(
            conn.execute(
                text("SELECT is_active FROM wizard_session WHERE id = :id"),
                {"id": session_id},
            ).scalar_one()
        )


def test_backfill_prefers_phone_then_membership_and_round_trips(tmp_path, monkeypatch):
    db_url = f"sqlite:///{tmp_path / 'ws.db'}"
    cfg = _cfg(db_url, monkeypatch)
    command.upgrade(cfg, PRE)
    engine = create_engine(db_url)
    user = uuid.uuid4().hex
    with engine.begin() as conn:
        old = _account(conn, "B")
        new = _account(conn, "A")
        _member(conn, new, user)  # the user has since joined A
        by_phone = _session(conn, user, _phone(conn, old))
        by_member = _session(conn, user)

    command.upgrade(cfg, POST)
    assert _owner(engine, by_phone) == old  # the line's household, not A
    assert _active(engine, by_phone) is True
    # No phone and several accounts: the session's household is unknown (the
    # user may have moved since) — attributed to the membership only to keep
    # the column non-null, and never resumable.
    assert _owner(engine, by_member) == new
    assert _active(engine, by_member) is False
    cols = {c["name"]: c for c in inspect(engine).get_columns("wizard_session")}
    assert cols["account_id"]["nullable"] is False

    command.downgrade(cfg, PRE)
    cols = {c["name"] for c in inspect(engine).get_columns("wizard_session")}
    assert "account_id" not in cols


def test_sole_account_fallback(tmp_path, monkeypatch):
    db_url = f"sqlite:///{tmp_path / 'ws.db'}"
    cfg = _cfg(db_url, monkeypatch)
    command.upgrade(cfg, PRE)
    engine = create_engine(db_url)
    with engine.begin() as conn:
        only = _account(conn, "home")
        sid = _session(conn, uuid.uuid4().hex)  # no phone, no membership
    command.upgrade(cfg, POST)
    assert _owner(engine, sid) == only
    assert _active(engine, sid) is True  # self-host: stays resumable


def test_undeterminable_session_aborts_before_any_write(tmp_path, monkeypatch):
    db_url = f"sqlite:///{tmp_path / 'ws.db'}"
    cfg = _cfg(db_url, monkeypatch)
    command.upgrade(cfg, PRE)
    engine = create_engine(db_url)
    with engine.begin() as conn:
        _account(conn, "A")
        _account(conn, "B")
        sid = _session(conn, uuid.uuid4().hex)
    with pytest.raises(RuntimeError, match=sid):
        command.upgrade(cfg, POST)
    cols = {c["name"] for c in inspect(engine).get_columns("wizard_session")}
    assert "account_id" not in cols


def test_empty_database_upgrades(tmp_path, monkeypatch):
    db_url = f"sqlite:///{tmp_path / 'ws.db'}"
    cfg = _cfg(db_url, monkeypatch)
    command.upgrade(cfg, "head")
    engine = create_engine(db_url)
    assert "account_id" in {
        c["name"] for c in inspect(engine).get_columns("wizard_session")
    }

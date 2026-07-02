"""Round-trip test for the voipms_account → provider_account migration.

Seeds the pre-migration schema, upgrades, asserts the credential blob decrypts
back to the original creds and the Phone FK was copied, then downgrades and
asserts the originals are restored.
"""

import json
import uuid
from pathlib import Path

import pytest
from alembic.config import Config
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, inspect, text

from alembic import command

BACKEND = Path(__file__).resolve().parents[1]
PRE = "m3n4o5p6q7r8"  # head before this migration
POST = "n4o5p6q7r8s9"
NOW = "2026-01-01 00:00:00"


@pytest.fixture
def _key(monkeypatch):
    key = Fernet.generate_key().decode()
    from app.config import Settings

    monkeypatch.setattr(
        "app.encryption.settings", Settings(encryption_key=key, testing=True)
    )
    import app.encryption as enc

    enc._get_fernet.cache_clear()
    yield
    enc._get_fernet.cache_clear()


def _cfg(db_url, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "database_url", db_url)
    cfg = Config()
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    return cfg


def test_migration_round_trip(tmp_path, monkeypatch, _key):
    db_url = f"sqlite:///{tmp_path / 'mig.db'}"
    cfg = _cfg(db_url, monkeypatch)
    command.upgrade(cfg, PRE)

    from app.encryption import decrypt, encrypt

    engine = create_engine(db_url)
    acct = str(uuid.uuid4())
    va_id = str(uuid.uuid4())
    phone_id = str(uuid.uuid4())
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO voipms_account (id, account_id, api_username, "
                "encrypted_api_password, voipms_account_id, created_at, updated_at) "
                "VALUES (:id, :aid, 'me@example.com', :pw, '100000', :now, :now)"
            ),
            {"id": va_id, "aid": acct, "pw": encrypt("secret-pass"), "now": NOW},
        )
        conn.execute(
            text(
                "INSERT INTO phone (id, account_id, voipms_account_id, did, "
                "friendly_name, sub_account_id, sub_account_name, "
                "encrypted_sub_account_password, pop_server, billing_type, status, "
                "e911_configured, created_at, updated_at) VALUES "
                "(:id, :aid, :va, '3035551234', '', '', '', '', '', "
                "'per_minute', 'provisioning', 0, :now, :now)"
            ),
            {"id": phone_id, "aid": acct, "va": va_id, "now": NOW},
        )

    # --- upgrade ---
    command.upgrade(cfg, POST)
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT id, account_id, provider, provider_native_id, "
                "encrypted_credentials FROM provider_account"
            )
        ).fetchall()
        assert len(rows) == 1
        pa = rows[0]._mapping
        assert str(pa["id"]) == va_id  # id reused → Phone FK is a copy
        assert pa["provider"] == "voipms"
        assert pa["provider_native_id"] == "100000"
        assert json.loads(decrypt(pa["encrypted_credentials"])) == {
            "api_username": "me@example.com",
            "api_password": "secret-pass",
        }
        phone_fk = conn.execute(
            text("SELECT provider_account_id FROM phone WHERE id = :id"),
            {"id": phone_id},
        ).scalar()
        assert str(phone_fk) == va_id
    assert not inspect(engine).has_table("voipms_account")

    # --- downgrade ---
    command.downgrade(cfg, PRE)
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT api_username, encrypted_api_password, voipms_account_id "
                "FROM voipms_account"
            )
        ).fetchall()
        assert len(rows) == 1
        vm = rows[0]._mapping
        assert vm["api_username"] == "me@example.com"
        assert decrypt(vm["encrypted_api_password"]) == "secret-pass"
        assert vm["voipms_account_id"] == "100000"
        phone_va = conn.execute(
            text("SELECT voipms_account_id FROM phone WHERE id = :id"),
            {"id": phone_id},
        ).scalar()
        assert str(phone_va) == va_id
    assert not inspect(engine).has_table("provider_account")


def test_upgrade_head_on_empty_db(tmp_path, monkeypatch, _key):
    """A fresh `alembic upgrade head` on an empty DB creates provider_account
    (and no voipms_account) — the backfill loop simply runs zero rows."""
    db_url = f"sqlite:///{tmp_path / 'empty.db'}"
    cfg = _cfg(db_url, monkeypatch)
    command.upgrade(cfg, "head")

    engine = create_engine(db_url)
    assert inspect(engine).has_table("provider_account")
    assert not inspect(engine).has_table("voipms_account")

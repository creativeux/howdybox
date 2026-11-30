"""WS8a provider_ref expand revision: round trip with data preserved, and the
ORM mirroring every write into the new column."""

import uuid
from datetime import time
from pathlib import Path

from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlmodel import Session

from alembic import command
from app.models.parental_controls import ScheduleType
from app.repositories.parental_controls import ParentalControlsRepository

BACKEND = Path(__file__).resolve().parents[1]
PRE = "o5p6q7r8s9t0"
POST = "p6q7r8s9t0u1"
NOW = "2026-01-01 00:00:00"
DID = "3035551234"


def _cfg(db_url, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "database_url", db_url)
    cfg = Config()
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    return cfg


def _seed(conn, account_id: str) -> None:
    conn.execute(
        text(
            "INSERT INTO allowed_contact (id, account_id, did, phone_number, "
            "display_name, voipms_filtering_id, created_at, emergency) VALUES "
            "(:id, :a, :did, :num, 'Grandma', :fid, :now, 0)"
        ),
        [
            {"id": uuid.uuid4().hex, "a": account_id, "did": DID, "num": n, "fid": f}
            | {"now": NOW}
            for n, f in (("5550001111", "123"), ("5550002222", ""))
        ],
    )
    conn.execute(
        text(
            "INSERT INTO phone_schedule (id, account_id, did, schedule_type, "
            "active_start, active_end, voipms_tc_id, created_at, updated_at) "
            "VALUES (:id, :a, :did, 'weekday', '07:00:00.000000', "
            "'20:00:00.000000', '4567', :now, :now)"
        ),
        {"id": uuid.uuid4().hex, "a": account_id, "did": DID, "now": NOW},
    )


def _rows(engine, table: str) -> list[tuple]:
    with engine.connect() as conn:
        return [
            tuple(r) for r in conn.execute(text(f"SELECT * FROM {table} ORDER BY id"))
        ]


def test_round_trip_preserves_data(tmp_path, monkeypatch):
    db_url = f"sqlite:///{tmp_path / 'ref.db'}"
    cfg = _cfg(db_url, monkeypatch)
    command.upgrade(cfg, PRE)
    engine = create_engine(db_url)
    with engine.begin() as conn:
        _seed(conn, uuid.uuid4().hex)
    before = {t: _rows(engine, t) for t in ("allowed_contact", "phone_schedule")}

    command.upgrade(cfg, POST)
    with engine.connect() as conn:
        assert sorted(
            conn.execute(
                text("SELECT voipms_filtering_id, provider_ref FROM allowed_contact")
            ).fetchall()
        ) == [("", ""), ("123", "123")]
        assert conn.execute(
            text("SELECT voipms_tc_id, provider_ref FROM phone_schedule")
        ).fetchall() == [("4567", "4567")]

    command.downgrade(cfg, PRE)
    inspector = inspect(engine)
    for table in ("allowed_contact", "phone_schedule"):
        assert "provider_ref" not in {c["name"] for c in inspector.get_columns(table)}
    assert {t: _rows(engine, t) for t in before} == before


def test_previous_release_insert_still_works_after_expand(tmp_path, monkeypatch):
    """The deploy window: old code inserts without provider_ref (server default)."""
    db_url = f"sqlite:///{tmp_path / 'window.db'}"
    cfg = _cfg(db_url, monkeypatch)
    command.upgrade(cfg, "head")
    engine = create_engine(db_url)
    with engine.begin() as conn:
        _seed(conn, uuid.uuid4().hex)
    with engine.connect() as conn:
        assert (
            conn.execute(text("SELECT provider_ref FROM phone_schedule")).scalar_one()
            == ""
        )


def test_orm_reads_legacy_column_and_mirrors_writes(tmp_path, monkeypatch):
    db_url = f"sqlite:///{tmp_path / 'orm.db'}"
    cfg = _cfg(db_url, monkeypatch)
    command.upgrade(cfg, "head")
    engine = create_engine(db_url)
    account_id = uuid.uuid4()
    with engine.begin() as conn:
        _seed(conn, account_id.hex)

    with Session(engine) as session:
        repo = ParentalControlsRepository(session, account_id)
        contacts = {c.phone_number: c for c in repo.get_contacts(DID)}
        # Rows written by the previous release are read from the legacy column.
        assert contacts["5550001111"].provider_ref == "123"
        repo.update_contact_filtering_id(contacts["5550002222"].id, "999")
        new = repo.add_contact(DID, "5550003333", "Aunt")
        repo.update_contact_filtering_id(new.id, "777")
        schedule = repo.upsert_schedule(DID, ScheduleType.WEEKEND, time(9), time(18))
        repo.update_schedule_tc_id(schedule.id, "888")
        session.commit()

    with engine.connect() as conn:
        assert sorted(
            conn.execute(
                text("SELECT voipms_filtering_id, provider_ref FROM allowed_contact")
            ).fetchall()
        ) == [
            # Written by the previous release during the deploy window and not
            # touched since: only the legacy column has it, which is why this
            # release reads that column and the switch release re-copies.
            ("123", ""),
            ("777", "777"),
            ("999", "999"),
        ]
        assert sorted(
            conn.execute(
                text("SELECT voipms_tc_id, provider_ref FROM phone_schedule")
            ).fetchall()
        ) == [("4567", ""), ("888", "888")]  # window row: legacy only

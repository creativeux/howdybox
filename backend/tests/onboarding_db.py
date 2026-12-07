"""SQLite engine for the extension-onboarding seam tests (S2, S3, S5).

- ``PRAGMA foreign_keys=ON`` on every connection, so an FK violation surfaces
  here as it would on PostgreSQL.
- SQLAlchemy's documented pysqlite savepoint workaround: pysqlite's own
  transaction handling breaks ``SAVEPOINT``; disable it and emit ``BEGIN``
  ourselves, so ``session.begin_nested()`` behaves as on PostgreSQL.
- ``fernet_key`` installs a throwaway encryption key for the test.
"""

from collections.abc import Iterator
from contextlib import contextmanager

from cryptography.fernet import Fernet
from sqlalchemy import Engine, event
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, create_engine

# Imported for their side effect: they register every core table.
from app.models import (  # noqa: F401
    account,
    parental_controls,
    password_reset,
    provider,
    snapshot,
    user,
    wizard,
)


def fk_engine() -> Engine:
    engine = create_engine(
        "sqlite://",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _on_connect(dbapi_connection, _record):  # type: ignore[no-untyped-def]
        dbapi_connection.isolation_level = None  # savepoint workaround
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    @event.listens_for(engine, "begin")
    def _on_begin(conn):  # type: ignore[no-untyped-def]
        conn.exec_driver_sql("BEGIN")

    SQLModel.metadata.create_all(engine)
    return engine


@contextmanager
def fernet_key(monkeypatch) -> Iterator[None]:  # type: ignore[no-untyped-def]
    import app.encryption as enc
    from app.config import Settings

    monkeypatch.setattr(
        "app.encryption.settings",
        Settings(encryption_key=Fernet.generate_key().decode(), testing=True),
    )
    enc._get_fernet.cache_clear()
    try:
        yield
    finally:
        enc._get_fernet.cache_clear()

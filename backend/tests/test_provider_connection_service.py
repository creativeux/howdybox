"""S5 — ProviderConnectionService.store_external_connection."""

import logging
import uuid
from unittest.mock import patch

import pytest
from sqlmodel import Session, select

from app.encryption import decrypt, encrypt
from app.models.account import Account, HouseholdNotFoundError
from app.models.provider import ProviderAccount, ProviderConnectionConflictError
from app.providers.base import ProviderAccessUnavailableError
from app.services.provider_connection import ProviderConnectionService
from tests.onboarding_db import fernet_key, fk_engine

PAYLOAD = '{"kind":"delegated","resolver":"test","scope":{"client_id":"555"}}'
OTHER_PAYLOAD = '{"kind":"delegated","resolver":"test","scope":{"client_id":"556"}}'


@pytest.fixture(autouse=True)
def _encryption(monkeypatch):
    with fernet_key(monkeypatch):
        yield


@pytest.fixture
def session():
    engine = fk_engine()
    with Session(engine) as s:
        yield s


@pytest.fixture
def household(session) -> Account:
    account = Account(name="Test House")
    session.add(account)
    session.flush()
    return account


@pytest.fixture
def svc(session) -> ProviderConnectionService:
    return ProviderConnectionService(session)


def _rows(session) -> list[ProviderAccount]:
    return list(session.exec(select(ProviderAccount)).all())


def _assert_no_payload(text: str) -> None:
    assert PAYLOAD not in text
    assert OTHER_PAYLOAD not in text
    assert "client_id" not in text


class TestCreate:
    def test_creates_and_flushes_one_row_without_commit(self, session, svc, household):
        with patch.object(session, "commit", wraps=session.commit) as spy:
            row_id = svc.store_external_connection(
                household.id, "voipms", PAYLOAD, provider_native_id="555"
            )
        spy.assert_not_called()
        rows = _rows(session)
        assert [r.id for r in rows] == [row_id]
        assert rows[0].account_id == household.id
        assert rows[0].provider == "voipms"
        assert rows[0].provider_native_id == "555"
        assert rows[0].encrypted_credentials != PAYLOAD
        assert decrypt(rows[0].encrypted_credentials) == PAYLOAD

    def test_equal_repeat_returns_same_id_and_adds_nothing(
        self, session, svc, household
    ):
        first = svc.store_external_connection(
            household.id, "voipms", PAYLOAD, provider_native_id="555"
        )
        before = _rows(session)[0].encrypted_credentials
        second = svc.store_external_connection(
            household.id, "voipms", PAYLOAD, provider_native_id="555"
        )
        assert second == first
        rows = _rows(session)
        assert len(rows) == 1
        assert rows[0].encrypted_credentials == before


class TestConflict:
    def test_different_payload_conflicts_and_row_unchanged(
        self, session, svc, household, caplog
    ):
        svc.store_external_connection(household.id, "voipms", PAYLOAD)
        before = _rows(session)[0].encrypted_credentials
        caplog.set_level(logging.DEBUG)
        with pytest.raises(ProviderConnectionConflictError) as info:
            svc.store_external_connection(household.id, "voipms", OTHER_PAYLOAD)
        rows = _rows(session)
        assert len(rows) == 1
        assert rows[0].encrypted_credentials == before
        assert info.value.account_id == household.id
        assert info.value.provider == "voipms"
        _assert_no_payload(caplog.text)
        _assert_no_payload(str(info.value))
        _assert_no_payload(repr(info.value))

    def test_different_native_id_conflicts(self, session, svc, household, caplog):
        svc.store_external_connection(
            household.id, "voipms", PAYLOAD, provider_native_id="555"
        )
        caplog.set_level(logging.DEBUG)
        with pytest.raises(ProviderConnectionConflictError) as info:
            svc.store_external_connection(
                household.id, "voipms", PAYLOAD, provider_native_id="556"
            )
        assert len(_rows(session)) == 1
        _assert_no_payload(caplog.text)
        _assert_no_payload(str(info.value))
        _assert_no_payload(repr(info.value))

    def test_two_existing_rows_conflict_even_if_one_is_equal(
        self, session, svc, household, caplog
    ):
        for _ in range(2):
            session.add(
                ProviderAccount(
                    account_id=household.id,
                    provider="voipms",
                    encrypted_credentials=encrypt(PAYLOAD),
                )
            )
        session.flush()
        caplog.set_level(logging.DEBUG)
        with pytest.raises(ProviderConnectionConflictError) as info:
            svc.store_external_connection(household.id, "voipms", PAYLOAD)
        assert len(_rows(session)) == 2
        _assert_no_payload(caplog.text)
        _assert_no_payload(str(info.value))
        _assert_no_payload(repr(info.value))

    def test_undecryptable_row_conflicts(self, session, svc, household, caplog):
        session.add(
            ProviderAccount(
                account_id=household.id,
                provider="voipms",
                encrypted_credentials="not-a-fernet-token",
            )
        )
        session.flush()
        caplog.set_level(logging.DEBUG)
        with pytest.raises(ProviderConnectionConflictError) as info:
            svc.store_external_connection(household.id, "voipms", PAYLOAD)
        rows = _rows(session)
        assert len(rows) == 1
        assert rows[0].encrypted_credentials == "not-a-fernet-token"
        _assert_no_payload(caplog.text)
        _assert_no_payload(str(info.value))
        _assert_no_payload(repr(info.value))

    def test_rows_for_other_providers_or_households_do_not_count(
        self, session, svc, household
    ):
        other = Account(name="Other House")
        session.add(other)
        session.add(
            ProviderAccount(
                account_id=other.id,
                provider="voipms",
                encrypted_credentials=encrypt(OTHER_PAYLOAD),
            )
        )
        session.add(
            ProviderAccount(
                account_id=household.id,
                provider="otherprovider",
                encrypted_credentials=encrypt(OTHER_PAYLOAD),
            )
        )
        session.flush()
        row_id = svc.store_external_connection(household.id, "voipms", PAYLOAD)
        assert session.get(ProviderAccount, row_id) is not None


class TestPreconditions:
    def test_unknown_provider_raises_and_writes_nothing(
        self, session, svc, household, caplog
    ):
        caplog.set_level(logging.DEBUG)
        with pytest.raises(ProviderAccessUnavailableError) as info:
            svc.store_external_connection(household.id, "nosuchprovider", PAYLOAD)
        assert _rows(session) == []
        _assert_no_payload(caplog.text)
        _assert_no_payload(str(info.value))
        _assert_no_payload(repr(info.value))

    def test_unknown_household_raises_and_writes_nothing(self, session, svc, caplog):
        caplog.set_level(logging.DEBUG)
        with pytest.raises(HouseholdNotFoundError) as info:
            svc.store_external_connection(uuid.uuid4(), "voipms", PAYLOAD)
        assert _rows(session) == []
        _assert_no_payload(caplog.text)
        _assert_no_payload(str(info.value))
        _assert_no_payload(repr(info.value))

    def test_unknown_provider_checked_before_household(self, session, svc):
        with pytest.raises(ProviderAccessUnavailableError):
            svc.store_external_connection(uuid.uuid4(), "nosuchprovider", PAYLOAD)

    def test_success_logs_no_payload(self, session, svc, household, caplog):
        caplog.set_level(logging.DEBUG)
        svc.store_external_connection(household.id, "voipms", PAYLOAD)
        _assert_no_payload(caplog.text)


class TestHouseholdLock:
    """Concurrent calls for one household serialise on its row lock. SQLite
    ignores FOR UPDATE, so the race itself can only be shown on PostgreSQL;
    here we pin that the lock is requested before the read, and that the
    statement carries FOR UPDATE on PostgreSQL."""

    def test_household_is_locked_before_connections_are_read(
        self, session, svc, household
    ):
        from app.repositories.account import AccountRepository
        from app.repositories.provider_account import ProviderAccountRepository

        calls: list[str] = []
        real_get = AccountRepository.get_account
        real_list = ProviderAccountRepository.list_for_account

        def get_account(self, account_id, *, for_update=False):
            calls.append(f"get_account(for_update={for_update})")
            return real_get(self, account_id, for_update=for_update)

        def list_for_account(self, account_id, provider):
            calls.append("list_for_account")
            return real_list(self, account_id, provider)

        with (
            patch.object(AccountRepository, "get_account", get_account),
            patch.object(
                ProviderAccountRepository, "list_for_account", list_for_account
            ),
        ):
            svc.store_external_connection(household.id, "voipms", PAYLOAD)
        assert calls == ["get_account(for_update=True)", "list_for_account"]

    def test_locking_query_is_select_for_update(self, session, household):
        from sqlalchemy.dialects import postgresql

        from app.repositories.account import AccountRepository

        with patch.object(session, "exec", wraps=session.exec) as spy:
            found = AccountRepository(session).get_account(
                household.id, for_update=True
            )
        assert found is not None and found.id == household.id
        stmt = spy.call_args.args[0]
        sql = str(stmt.compile(dialect=postgresql.dialect()))
        assert "FOR UPDATE" in sql
        assert "FROM account" in sql

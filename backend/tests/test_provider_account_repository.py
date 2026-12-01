import uuid
from datetime import timedelta

import pytest
from sqlmodel import Session, SQLModel, create_engine

from app.models.provider import Provider, ProviderAccount
from app.repositories.provider_account import ProviderAccountRepository


@pytest.fixture
def session():
    engine = create_engine("sqlite://", echo=False)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


ACCOUNT_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


def _repo(session) -> ProviderAccountRepository:
    return ProviderAccountRepository(session)


def test_create_and_get():
    engine = create_engine("sqlite://", echo=False)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        repo = _repo(session)
        pa = repo.create(
            ACCOUNT_ID,
            Provider.VOIPMS,
            encrypted_credentials="blob",
            provider_native_id="100000",
        )
        assert isinstance(pa, ProviderAccount)

        got = repo.get(ACCOUNT_ID, Provider.VOIPMS)
        assert got is not None
        assert got.id == pa.id
        assert got.provider == Provider.VOIPMS
        assert got.encrypted_credentials == "blob"
        assert got.provider_native_id == "100000"


def test_get_returns_none_when_absent(session):
    assert _repo(session).get(ACCOUNT_ID, Provider.VOIPMS) is None


def test_get_by_id(session):
    repo = _repo(session)
    pa = repo.create(ACCOUNT_ID, Provider.VOIPMS, encrypted_credentials="b")
    assert repo.get_by_id(pa.id) is not None
    assert repo.get_by_id(uuid.uuid4()) is None


def test_multiple_per_household_returns_first(session):
    """No unique (account_id, provider) — households may have multiple."""
    repo = _repo(session)
    first = repo.create(ACCOUNT_ID, Provider.VOIPMS, encrypted_credentials="a")
    repo.create(ACCOUNT_ID, Provider.VOIPMS, encrypted_credentials="b")
    assert len(repo.list_by_account(ACCOUNT_ID)) == 2
    assert repo.get(ACCOUNT_ID, Provider.VOIPMS).id == first.id


def test_update_credentials(session):
    repo = _repo(session)
    repo.create(ACCOUNT_ID, Provider.VOIPMS, encrypted_credentials="old")
    updated = repo.update_credentials(ACCOUNT_ID, Provider.VOIPMS, "new")
    assert updated.encrypted_credentials == "new"
    assert repo.get(ACCOUNT_ID, Provider.VOIPMS).encrypted_credentials == "new"


def test_update_credentials_raises_when_absent(session):
    with pytest.raises(ValueError, match="No"):
        _repo(session).update_credentials(ACCOUNT_ID, Provider.VOIPMS, "x")


def test_list_for_account_returns_every_row_for_the_pair_oldest_first(session):
    repo = _repo(session)
    other = uuid.UUID("00000000-0000-0000-0000-000000000002")
    first = repo.create(ACCOUNT_ID, "voipms", encrypted_credentials="a")
    second = repo.create(ACCOUNT_ID, "voipms", encrypted_credentials="b")
    # Same-microsecond defaults would tie; make the order explicit.
    second.created_at = first.created_at + timedelta(seconds=1)
    session.add(second)
    session.flush()
    repo.create(ACCOUNT_ID, "otherprovider", encrypted_credentials="c")
    repo.create(other, "voipms", encrypted_credentials="d")
    assert [r.id for r in repo.list_for_account(ACCOUNT_ID, "voipms")] == [
        first.id,
        second.id,
    ]
    assert repo.list_for_account(other, "otherprovider") == []

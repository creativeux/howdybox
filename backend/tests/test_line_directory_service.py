import uuid

import pytest
from sqlmodel import Session, SQLModel, create_engine, select

from app.models.parental_controls import DIDOption, ProviderLine, VoicemailOption
from app.models.wizard import BillingType, Phone
from app.repositories.phone import PhoneRepository
from app.repositories.protocols import LineDirectoryRepository
from app.services.line_directory import LineDirectoryService


class FakeLineDirectoryRepository(LineDirectoryRepository):
    def __init__(self, dids=None, voicemails=None):
        self._dids = dids or []
        self._voicemails = voicemails or []
        self.closed = False

    async def list_dids(self) -> list[DIDOption]:
        return self._dids

    async def list_voicemails(self) -> list[VoicemailOption]:
        return self._voicemails

    async def close(self) -> None:
        self.closed = True


@pytest.mark.asyncio
async def test_list_dids_delegates():
    dids = [DIDOption(did="7205551234", description="Kitchen")]
    service = LineDirectoryService(FakeLineDirectoryRepository(dids=dids))
    assert await service.list_dids() == dids


@pytest.mark.asyncio
async def test_list_voicemails_delegates():
    vms = [VoicemailOption(mailbox="101", name="Kids")]
    service = LineDirectoryService(FakeLineDirectoryRepository(voicemails=vms))
    assert await service.list_voicemails() == vms


@pytest.mark.asyncio
async def test_close_delegates_to_repo():
    repo = FakeLineDirectoryRepository()
    service = LineDirectoryService(repo)
    await service.close()
    assert repo.closed is True


# --- WS1: adoption of unclaimed provider lines ---

OWN = uuid.UUID("aaaaaaaa-0000-0000-0000-000000000001")
OTHER = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000002")
PA_ID = uuid.UUID("cccccccc-0000-0000-0000-000000000003")


class FakeLinesRepository(FakeLineDirectoryRepository):
    def __init__(self, lines):
        super().__init__()
        self._lines = lines

    async def list_lines(self) -> list[ProviderLine]:
        return self._lines


@pytest.fixture
def session():
    engine = create_engine("sqlite://", echo=False)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def _scoped(session, lines) -> LineDirectoryService:
    return LineDirectoryService(
        FakeLinesRepository(lines),
        session=session,
        account_id=OWN,
        provider_account_id=PA_ID,
    )


@pytest.mark.asyncio
async def test_list_adopts_unclaimed_lines(session):
    lines = [ProviderLine(did="7205551234", description="Kitchen", sub_account="1_k")]
    result = await _scoped(session, lines).list_dids()

    assert result == [DIDOption(did="7205551234", description="Kitchen")]
    phone = PhoneRepository(session).get_by_did("7205551234", OWN)
    assert phone is not None
    assert phone.provider_account_id == PA_ID
    assert phone.sub_account_name == "1_k"
    assert phone.billing_type is None


@pytest.mark.asyncio
async def test_line_owned_by_another_account_is_neither_adopted_nor_listed(session):
    PhoneRepository(session).create(OTHER, "7205559999", BillingType.FLAT)
    session.commit()
    lines = [
        ProviderLine(did="7205559999", description="Theirs"),
        ProviderLine(did="7205551234", description="Mine"),
    ]

    result = await _scoped(session, lines).list_dids()

    assert [d.did for d in result] == ["7205551234"]
    assert PhoneRepository(session).get_by_did("7205559999", OWN) is None
    assert len(session.exec(select(Phone).where(Phone.did == "7205559999")).all()) == 1


@pytest.mark.asyncio
async def test_listing_is_idempotent(session):
    PhoneRepository(session).create(OWN, "7205550000", BillingType.FLAT)
    session.commit()
    lines = [
        ProviderLine(did="7205550000", description="Wizard line"),
        ProviderLine(did="7205551234", description="Bought on voip.ms"),
    ]

    first = await _scoped(session, lines).list_dids()
    second = await _scoped(session, lines).list_dids()

    assert first == second
    assert [d.did for d in second] == ["7205550000", "7205551234"]
    assert len(session.exec(select(Phone)).all()) == 2  # no duplicates


def test_scoped_listing_requires_account_id(session):
    with pytest.raises(ValueError, match="account_id"):
        LineDirectoryService(FakeLineDirectoryRepository(), session=session)


# --- PR #40 review: adoption race on a GET (phone.did is unique) ---


def _stale_owners(monkeypatch) -> None:
    """Simulate a concurrent request: the ownership read sees no row, but one
    is committed before this request's insert."""
    monkeypatch.setattr(PhoneRepository, "owners_by_did", lambda self, dids: {})


@pytest.mark.asyncio
async def test_concurrent_adoption_by_same_account_yields_one_row(session, monkeypatch):
    PhoneRepository(session).create_adopted(OWN, "7205551234", PA_ID)
    session.commit()
    _stale_owners(monkeypatch)
    lines = [ProviderLine(did="7205551234", description="Kitchen")]

    result = await _scoped(session, lines).list_dids()

    assert result == [DIDOption(did="7205551234", description="Kitchen")]
    rows = session.exec(select(Phone).where(Phone.did == "7205551234")).all()
    assert [r.account_id for r in rows] == [OWN]


@pytest.mark.asyncio
async def test_lost_adoption_race_to_another_account_is_not_listed(
    session, monkeypatch
):
    PhoneRepository(session).create(OTHER, "7205559999", BillingType.FLAT)
    session.commit()
    _stale_owners(monkeypatch)
    lines = [
        ProviderLine(did="7205559999", description="Theirs"),
        ProviderLine(did="7205551234", description="Mine"),
    ]

    result = await _scoped(session, lines).list_dids()

    assert [d.did for d in result] == ["7205551234"]
    rows = session.exec(select(Phone)).all()
    assert sorted((r.did, r.account_id) for r in rows) == [
        ("7205551234", OWN),
        ("7205559999", OTHER),
    ]

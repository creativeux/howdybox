"""``CallPolicyService.policy_for`` (WS8b §3.8): the policy a call-time
provider would read. Database only, scoped like ``get_provider``."""

import uuid
from datetime import time

import pytest
from sqlalchemy import event
from sqlmodel import Session, SQLModel, create_engine

from app.config import settings
from app.models.parental_controls import (
    AllowedContact,
    ParentalControls,
    PhoneSchedule,
    ScheduleType,
)
from app.models.provider import ProviderAccount
from app.models.wizard import BillingType
from app.repositories.phone import PhoneRepository
from app.services.call_policy import CallPolicyService

DID = "3035550100"
HOUSEHOLD = uuid.UUID("cccccccc-0000-0000-0000-000000000001")
OTHER = uuid.UUID("cccccccc-0000-0000-0000-000000000002")


@pytest.fixture
def session():
    engine = create_engine("sqlite://", echo=False)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def _account(
    session: Session, account_id: uuid.UUID, provider: str | None = None
) -> ProviderAccount:
    pa = ProviderAccount(
        account_id=account_id,
        provider=provider or settings.provider,
        encrypted_credentials="",
    )
    session.add(pa)
    session.commit()
    return pa


def _line(
    session: Session, pa: ProviderAccount | None, *, controls: bool = True
) -> None:
    PhoneRepository(session).create(
        HOUSEHOLD,
        DID,
        BillingType.PER_MINUTE,
        provider_account_id=pa.id if pa is not None else None,
    )
    if controls:
        session.add(
            ParentalControls(
                account_id=HOUSEHOLD, did=DID, sub_account_id="line", voicemail_id="101"
            )
        )
        session.add(
            AllowedContact(
                account_id=HOUSEHOLD,
                did=DID,
                phone_number="3035551111",
                display_name="Grandma",
            )
        )
        session.add(
            PhoneSchedule(
                account_id=HOUSEHOLD,
                did=DID,
                schedule_type=ScheduleType.WEEKDAY,
                active_start=time(7),
                active_end=time(20),
            )
        )
    session.commit()


def test_the_linked_provider_account_reads_the_policy(session) -> None:
    pa = _account(session, HOUSEHOLD)
    _line(session, pa)
    policy = CallPolicyService(session).policy_for(pa.id, DID)
    assert policy is not None
    assert (policy.number, policy.line_ref, policy.voicemail_ref) == (
        DID,
        "line",
        "101",
    )
    assert [c.label for c in policy.contacts] == ["Grandma"]
    assert [(w.kind, w.start, w.end) for w in policy.windows] == [
        (ScheduleType.WEEKDAY, time(7), time(20))
    ]


def test_an_unlinked_phone_uses_the_households_account(session) -> None:
    pa = _account(session, HOUSEHOLD)
    _line(session, None)
    assert CallPolicyService(session).policy_for(pa.id, DID) is not None


def test_an_unlinked_phone_is_not_another_providers(session) -> None:
    pa = _account(session, HOUSEHOLD, provider="otherprovider")
    _line(session, None)
    assert CallPolicyService(session).policy_for(pa.id, DID) is None


def test_another_provider_account_of_the_household_reads_nothing(session) -> None:
    linked = _account(session, HOUSEHOLD)
    other = _account(session, HOUSEHOLD, provider="otherprovider")
    _line(session, linked)
    assert CallPolicyService(session).policy_for(other.id, DID) is None


def test_another_household_reads_nothing(session) -> None:
    pa = _account(session, HOUSEHOLD)
    foreign = _account(session, OTHER)
    _line(session, pa)
    assert CallPolicyService(session).policy_for(foreign.id, DID) is None


def test_unknown_account_number_or_controls_read_nothing(session) -> None:
    pa = _account(session, HOUSEHOLD)
    _line(session, pa, controls=False)
    service = CallPolicyService(session)
    assert service.policy_for(uuid.uuid4(), DID) is None
    assert service.policy_for(pa.id, "3035559999") is None
    assert service.policy_for(pa.id, DID) is None


def test_at_most_five_queries_and_no_provider_access(session, monkeypatch) -> None:
    pa = _account(session, HOUSEHOLD)
    _line(session, pa)
    session.expire_all()

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("policy_for opened provider access")

    monkeypatch.setattr("app.dependencies.get_provider", refuse)
    monkeypatch.setattr("app.repositories.voipms.client_factory.make_client", refuse)

    statements: list[str] = []

    def count(*args: object) -> None:
        statements.append(str(args[2]))

    engine = session.get_bind()
    event.listen(engine, "before_cursor_execute", count)
    try:
        assert CallPolicyService(session).policy_for(pa.id, DID) is not None
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert len(statements) <= 5

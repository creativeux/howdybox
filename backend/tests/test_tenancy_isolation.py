"""WS1 cross-tenant isolation, end to end over a real database.

Two households (A and B), each with its own phone, provider credentials and
parental-controls rows. Every per-DID endpoint called by the *other* household
must answer 404 ``Phone not found`` without building a provider client (so no
provider call is possible) and without touching any row. Request-supplied
provider sub-accounts are own-checked the same way.
"""

import uuid
from collections.abc import Iterator
from datetime import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlmodel import Session, SQLModel, create_engine

from app.clients.voipms import VoipMsClient
from app.db import get_session
from app.dependencies import get_current_account_id
from app.main import app
from app.models.parental_controls import ScheduleType
from app.models.provider import Provider
from app.models.wizard import BillingType, PhoneStatus
from app.repositories.parental_controls import ParentalControlsRepository
from app.repositories.phone import PhoneRepository
from app.repositories.provider_account import ProviderAccountRepository
from app.repositories.voipms.client_factory import set_client_factory
from app.repositories.voipms.credentials import VoipMsCredentials
from app.services.call_policy import build_policy
from tests.conftest import CSRF_HEADERS

ACCOUNT_A = uuid.UUID("aaaaaaaa-0000-0000-0000-000000000001")
ACCOUNT_B = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000002")
DID_A = "3035550001"
DID_B = "3035550002"
SUB_A = "100000_alpha"
SUB_B = "100000_bravo"
TABLES = ("phone", "parental_controls", "allowed_contact", "phone_schedule")

http = TestClient(app)

# Seeded contact id per household (filled by the ``engine`` fixture).
CONTACTS: dict[uuid.UUID, uuid.UUID] = {}


@pytest.fixture
def _key(monkeypatch):
    from app.config import Settings

    monkeypatch.setattr(
        "app.encryption.settings",
        Settings(encryption_key=Fernet.generate_key().decode(), testing=True),
    )
    import app.encryption as enc

    enc._get_fernet.cache_clear()
    yield
    enc._get_fernet.cache_clear()


def _seed_household(session: Session, account_id: uuid.UUID, did: str, sub: str):
    pa = ProviderAccountRepository(session).create(
        account_id,
        Provider.VOIPMS,
        encrypted_credentials=VoipMsCredentials(
            f"{sub}@example.com", "pw"
        ).to_encrypted(),
    )
    phone = PhoneRepository(session).create(
        account_id, did, BillingType.PER_MINUTE, provider_account_id=pa.id
    )
    PhoneRepository(session).update(
        phone.id, sub_account_name=sub, status=PhoneStatus.ACTIVE
    )
    repo = ParentalControlsRepository(session, account_id)
    repo.create_controls(did, sub, "101")
    contact = repo.add_contact(did, "5559876543", "Grandma")
    repo.update_contact_filtering_id(contact.id, f"filter-{sub}")
    repo.upsert_schedule(did, ScheduleType.WEEKDAY, time(7), time(20))
    return contact.id


@pytest.fixture
def engine(tmp_path, _key) -> Iterator[Engine]:
    eng = create_engine(
        f"sqlite:///{tmp_path / 'tenancy.db'}",
        connect_args={"check_same_thread": False},
    )
    SQLModel.metadata.create_all(eng)
    with Session(eng) as s:
        contact_a = _seed_household(s, ACCOUNT_A, DID_A, SUB_A)
        contact_b = _seed_household(s, ACCOUNT_B, DID_B, SUB_B)
        s.commit()
    CONTACTS.clear()
    CONTACTS.update({ACCOUNT_A: contact_a, ACCOUNT_B: contact_b})

    def _session() -> Iterator[Session]:
        with Session(eng) as s:
            yield s

    app.dependency_overrides[get_session] = _session
    yield eng
    eng.dispose()


@pytest.fixture
def fake_client_cls() -> Iterator[MagicMock]:
    """Stands in for VoipMsClient; records construction and every call."""
    cls = MagicMock(name="VoipMsClient")
    cls.return_value = AsyncMock(spec=VoipMsClient)
    # The factory every VoIP.ms client is made through (reset by conftest).
    set_client_factory(cls)
    yield cls


def _as(account_id: uuid.UUID) -> None:
    app.dependency_overrides[get_current_account_id] = lambda: account_id


def _snapshot(engine: Engine) -> dict[str, list[tuple]]:
    with engine.connect() as conn:
        return {
            t: [tuple(r) for r in conn.execute(text(f"SELECT * FROM {t} ORDER BY id"))]
            for t in TABLES
        }


def _per_did_requests(did: str, contact_id: uuid.UUID) -> list[tuple[str, str, dict]]:
    base = f"/api/v1/phones/{did}"
    return [
        ("GET", f"{base}/controls", {}),
        ("POST", f"{base}/controls/enable", {"json": {}}),
        ("POST", f"{base}/controls/disable", {}),
        (
            "PUT",
            f"{base}/controls/after-hours",
            {"json": {"after_hours_action": "busy"}},
        ),
        ("PUT", f"{base}/controls/allow-all", {"json": {"allow_all_callers": True}}),
        (
            "PUT",
            f"{base}/controls/lock-international",
            {"json": {"lock_international": False}},
        ),
        ("PUT", f"{base}/timezone", {"json": {"timezone": "America/Chicago"}}),
        ("GET", f"{base}/contacts", {}),
        (
            "POST",
            f"{base}/contacts",
            {"json": {"phone_number": "5550001111", "display_name": "Mallory"}},
        ),
        (
            "PUT",
            f"{base}/contacts/{contact_id}/emergency",
            {"json": {"emergency": True}},
        ),
        ("DELETE", f"{base}/contacts/{contact_id}", {}),
        (
            "PUT",
            f"{base}/schedule",
            {
                "json": {
                    "schedules": [
                        {
                            "schedule_type": "weekday",
                            "active_start": "08:00",
                            "active_end": "18:00",
                        }
                    ]
                }
            },
        ),
        ("DELETE", f"{base}/schedule", {}),
        ("GET", f"/api/calls?did={did}", {}),
        ("GET", f"/api/diagnostics?did={did}", {}),
        ("GET", f"/api/diagnostics/snapshot?did={did}", {}),
        ("POST", f"/api/diagnostics/remediate/parental-controls-sync?did={did}", {}),
    ]


@pytest.mark.parametrize(
    ("caller", "owner", "victim_did"),
    [(ACCOUNT_B, ACCOUNT_A, DID_A), (ACCOUNT_A, ACCOUNT_B, DID_B)],
    ids=["B-reads-A", "A-reads-B"],
)
def test_cross_tenant_did_is_404_without_provider_call(
    engine, fake_client_cls, caller, owner, victim_did
):
    before = _snapshot(engine)
    _as(caller)
    contact_id = CONTACTS[owner]

    for method, url, kwargs in _per_did_requests(victim_did, contact_id):
        resp = http.request(method, url, headers=CSRF_HEADERS, **kwargs)
        assert resp.status_code == 404, (method, url, resp.text)
        assert resp.json() == {"detail": "Phone not found"}, (method, url)
        assert victim_did not in resp.text

    fake_client_cls.assert_not_called()  # no client → no provider call possible
    assert _snapshot(engine) == before


def test_owner_can_read_own_line(engine, fake_client_cls):
    """Positive control: the hard-fail does not block the owning household."""
    _as(ACCOUNT_A)
    resp = http.get(f"/api/v1/phones/{DID_A}/controls")
    assert resp.status_code == 200
    assert resp.json()["did"] == DID_A
    assert len(resp.json()["contacts"]) == 1
    # Built from A's own per-phone credentials.
    fake_client_cls.assert_called_once_with(f"{SUB_A}@example.com", "pw")


def test_foreign_contact_id_on_own_line_is_404_and_untouched(engine, fake_client_cls):
    """B owns its DID but passes A's contact id: the scoped repository cannot
    see it, so nothing is deleted and A's provider filter is never touched."""
    before = _snapshot(engine)
    _as(ACCOUNT_B)
    contact_a = CONTACTS[ACCOUNT_A]

    resp = http.delete(
        f"/api/v1/phones/{DID_B}/contacts/{contact_a}", headers=CSRF_HEADERS
    )
    assert resp.status_code == 404
    resp = http.put(
        f"/api/v1/phones/{DID_B}/contacts/{contact_a}/emergency",
        json={"emergency": True},
        headers=CSRF_HEADERS,
    )
    assert resp.status_code == 404

    instance = fake_client_cls.return_value
    instance.del_caller_id_filtering.assert_not_called()
    instance.set_caller_id_filtering.assert_not_called()
    assert _snapshot(engine) == before


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/diagnostics"),
        ("GET", "/api/diagnostics/snapshot"),
        ("GET", "/api/diagnostics/remediate/registration-interval/status"),
        ("POST", "/api/diagnostics/remediate/registration-interval"),
    ],
)
def test_request_supplied_foreign_sub_account_is_404_without_provider_call(
    engine, fake_client_cls, method, path
):
    before = _snapshot(engine)
    _as(ACCOUNT_B)

    resp = http.request(method, path, params={"account": SUB_A}, headers=CSRF_HEADERS)

    assert resp.status_code == 404
    assert resp.json() == {"detail": "Phone not found"}
    assert SUB_A not in resp.text
    fake_client_cls.assert_not_called()
    assert _snapshot(engine) == before


def test_request_supplied_unknown_sub_account_is_404(engine, fake_client_cls):
    _as(ACCOUNT_A)
    resp = http.get("/api/diagnostics", params={"account": "999999_nobody"})
    assert resp.status_code == 404
    fake_client_cls.assert_not_called()


def test_request_supplied_own_sub_account_proceeds(engine, fake_client_cls):
    _as(ACCOUNT_A)
    with patch("app.routers.diagnostics.DiagnosticsService") as svc_cls:
        svc = AsyncMock()
        svc.run_diagnostics.side_effect = RuntimeError("stop after ownership")
        svc_cls.return_value = svc
        with pytest.raises(RuntimeError, match="stop after ownership"):
            http.get("/api/diagnostics", params={"account": SUB_A})
    svc.run_diagnostics.assert_awaited_once_with(account=SUB_A, did=None)
    _, kwargs = svc_cls.call_args
    assert kwargs["account_id"] == ACCOUNT_A


def test_service_pc_context_is_account_scoped(engine):
    """Diagnostics, snapshot and contact-name lookups read only the caller's
    parental-controls rows, even for a DID that exists in another account."""
    from app.services.contacts import ContactDirectoryService
    from app.services.diagnostics import DiagnosticsService
    from app.services.snapshot import SnapshotService

    with Session(engine) as s:
        own = DiagnosticsService(AsyncMock(), session=s, account_id=ACCOUNT_A)
        foreign = DiagnosticsService(AsyncMock(), session=s, account_id=ACCOUNT_B)
        assert own._get_parental_controls_summary(DID_A) is not None
        assert foreign._get_parental_controls_summary(DID_A) is None

        snap = SnapshotService(s)
        assert snap._build_pc_context(DID_A, ACCOUNT_A) is not None
        assert snap._build_pc_context(DID_A, ACCOUNT_B) is None
        assert snap._build_pc_context(DID_A, None) is None

        # The drift check plans from the household's own policy (§10).
        ctx = snap._build_pc_context(DID_A, ACCOUNT_A)
        assert ctx is not None
        repo = ParentalControlsRepository(s, ACCOUNT_A)
        rows = repo.get_schedules(DID_A)
        assert ctx["policy"] == build_policy(
            repo.get_controls(DID_A), repo.get_contacts(DID_A), rows
        )
        assert ctx["policy"].number == DID_A
        assert ctx["window_refs"] == {r.schedule_type: r.provider_ref for r in rows}

        assert ContactDirectoryService(s, ACCOUNT_A).contact_name_map(DID_A)
        assert ContactDirectoryService(s, ACCOUNT_B).contact_name_map(DID_A) == {}


def test_diagnostics_service_refuses_unscoped_session():
    from app.services.diagnostics import DiagnosticsService

    with pytest.raises(ValueError, match="account_id"):
        DiagnosticsService(AsyncMock(), session=MagicMock(spec=Session))

"""WS6 acceptance bar — shared-tenancy isolation, end to end.

Two households whose ``provider_account`` rows are ``delegated`` to the same
credential resolver with different reseller clients, on a deployment whose
active provisioning strategy is ``SHARED``. Every router is driven over HTTP
against one VoIP.ms account in the provider mock holding **both**
households' numbers, sub-accounts, mailboxes, time conditions, filters and call
records (``app/devtools/provider_mocks/voipms/``; it fails open exactly where
the real API does), reached through the real client.

For each household, over every request:

(a) every provider listing call carries the caller's client id (and the
    unscoped listings — ``getCDR``, ``getBalance``, an unfiltered
    ``getDIDsInfo`` / ``getSubAccounts`` — are never made);
(b) no response contains the other household's DID, sub-account, mailbox,
    contact, time condition or call record;
(c) no provider call carries an identifier belonging to the other household,
    and the other household's provider objects are left untouched;
(d) the diagnostic snapshot (and its availability check) is 409 with zero
    provider calls.

Plus the dedicated-tenancy oracle: the same routes over a ``direct`` row send
no ``client`` / ``reseller_*`` parameter and none of the scoped methods.
"""

import copy
import uuid
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from unittest.mock import AsyncMock, patch

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, SQLModel, create_engine

from app.config import settings
from app.db import get_session
from app.dependencies import get_current_account_id, get_current_user_id
from app.devtools.provider_mocks.voipms.testing import use_world
from app.devtools.provider_mocks.voipms.world import (
    CallerIdFilter,
    Cdr,
    Did,
    Mailbox,
    SubAccount,
    TimeCondition,
    VoipMsWorld,
)
from app.encryption import encrypt
from app.main import app
from app.models.account import Account, AccountMembership
from app.models.parental_controls import ScheduleType
from app.models.provider import Provider
from app.models.provisioning import ProviderTenancy, PurchaseRequest
from app.models.user import User
from app.models.wizard import BillingType, PhoneStatus
from app.providers.credentials import register_credential_resolver
from app.repositories.account import AccountRepository
from app.repositories.parental_controls import ParentalControlsRepository
from app.repositories.phone import PhoneRepository
from app.repositories.protocols import BalanceRepository
from app.repositories.provider_account import ProviderAccountRepository
from app.repositories.voipms.adapter import VoipMsAdapter
from app.repositories.voipms.credentials import (
    VoipMsCredentials,
    delegated_credentials_payload,
)
from app.repositories.voipms.scope import DidFees, VoipMsScope, provider_today
from app.repositories.wizard import WizardRepository
from app.services.provisioning import register_strategy
from tests.conftest import CSRF_HEADERS

RESOLVER = "isolation_operator"
OPERATOR = {"api_username": "operator@example.com", "api_password": "op-pw"}

http = TestClient(app)

# Noon today on this machine's calendar: the call history's default window
# ends at today's local date, and an hour ago in UTC is already tomorrow's
# date there during a US evening.
_RECENT = datetime.combine(date.today(), time(12)).astimezone(UTC)


@dataclass(frozen=True)
class Household:
    name: str
    account_id: uuid.UUID
    user_id: uuid.UUID
    client_id: str
    did: str
    sub: str
    sub_id: str
    mailbox: str
    contact: str
    tc_id: str
    filter_id: str
    cdr_in: str
    cdr_out: str

    def markers(self) -> dict[str, str]:
        """Identifiers that must never reach the other household (text-safe:
        none can occur by chance in a UUID, date or amount)."""
        return {
            "client": self.client_id,
            "did": self.did,
            "sub-account": self.sub,
            "mailbox": self.mailbox,
            "contact": self.contact,
            "time condition": self.tc_id,
            "filter": self.filter_id,
            "call record (in)": self.cdr_in,
            "call record (out)": self.cdr_out,
        }


ALPHA = Household(
    name="alpha",
    account_id=uuid.UUID("aaaaaaaa-0000-0000-0000-000000000001"),
    user_id=uuid.UUID("aaaaaaaa-0000-0000-0000-0000000000a1"),
    client_id="client-alpha",
    did="3035550001",
    sub="100000_alpha",
    sub_id="77001",
    mailbox="mb-alpha",
    contact="5550001111",
    tc_id="tc-alpha",
    filter_id="flt-alpha",
    cdr_in="cdr-alpha-in",
    cdr_out="cdr-alpha-out",
)
BRAVO = Household(
    name="bravo",
    account_id=uuid.UUID("bbbbbbbb-0000-0000-0000-000000000002"),
    user_id=uuid.UUID("bbbbbbbb-0000-0000-0000-0000000000b2"),
    client_id="client-bravo",
    did="3035550002",
    sub="100000_bravo",
    sub_id="77002",
    mailbox="mb-bravo",
    contact="5550002222",
    tc_id="tc-bravo",
    filter_id="flt-bravo",
    cdr_in="cdr-bravo-in",
    cdr_out="cdr-bravo-out",
)
HOUSEHOLDS = (ALPHA, BRAVO)
OTHER = {ALPHA.name: BRAVO, BRAVO.name: ALPHA}

# Provider listings that must carry the caller's client id.
SCOPED_LISTINGS = {"getResellerCDR", "getResellerBalance"}
# Listings that would return every household's data: never made when scoped.
UNSCOPED_LISTINGS = {"getCDR", "getBalance"}


# --- fixtures -------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    from app.config import Settings

    monkeypatch.setattr(
        "app.encryption.settings",
        Settings(encryption_key=Fernet.generate_key().decode(), testing=True),
    )
    import app.encryption as enc

    enc._get_fernet.cache_clear()
    yield
    enc._get_fernet.cache_clear()


class OperatorResolver:
    slug = RESOLVER

    def resolve(self) -> Mapping[str, str]:
        return dict(OPERATOR)


class ManagedStrategy:
    slug = "managed_test"
    display_name = "Managed (test)"
    provider_tenancy = ProviderTenancy.SHARED

    async def authorize_purchase(
        self,
        account_id: uuid.UUID,
        purchase: PurchaseRequest,
        balance: BalanceRepository,
    ) -> None:
        return None


def _world(*, delegated: bool) -> VoipMsWorld:
    world = VoipMsWorld(known_clients={h.client_id for h in HOUSEHOLDS})
    for h in HOUSEHOLDS:
        world.dids.append(Did(h.did, f"tc:{h.tc_id}", h.client_id))
        # A household's line sits on its client and package; a dedicated
        # account's own line carries no reseller fields.
        world.sub_accounts.append(
            SubAccount(
                h.sub_id,
                h.sub,
                h.client_id if delegated else "",
                callerid_number=h.did,
                package=f"pkg-{h.name}" if delegated else "",
            )
        )
        world.mailboxes.append(Mailbox(h.mailbox))
        world.time_conditions.append(
            TimeCondition(
                timecondition=h.tc_id,
                name=f"HB {h.name}",
                routing_match=f"account:{h.sub}",
                routing_nomatch=f"vm:{h.mailbox}",
                starthour="7",
                startminute="0",
                endhour="20",
                endminute="0",
                weekdaystart="1",
                weekdayend="5",
            )
        )
        world.filters.append(
            CallerIdFilter(
                filtering=h.filter_id,
                callerid=h.contact,
                did=h.did,
                routing=f"account:{h.sub}",
            )
        )
        world.cdrs += [
            # Today: inside the call history's default look-back.
            Cdr(h.cdr_in, h.client_id, "incoming", h.did, h.contact, at=_RECENT),
            Cdr(h.cdr_out, h.client_id, "outgoing", h.contact, h.did, h.sub, _RECENT),
        ]
        world.balances[h.client_id] = "10.00"
    return world


def _seed(session: Session, h: Household, *, delegated: bool) -> None:
    if delegated:
        blob = encrypt(
            delegated_credentials_payload(
                RESOLVER,
                VoipMsScope(
                    client_id=h.client_id,
                    package_id=f"pkg-{h.name}",
                    did_fees=DidFees(monthly="2.00", setup="0.00", minute="0.01"),
                ),
            )
        )
    else:
        blob = VoipMsCredentials(f"{h.name}@example.com", "pw").to_encrypted()
    pa = ProviderAccountRepository(session).create(
        h.account_id, Provider.VOIPMS, encrypted_credentials=blob
    )
    phones = PhoneRepository(session)
    phone = phones.create(
        h.account_id, h.did, BillingType.PER_MINUTE, provider_account_id=pa.id
    )
    phones.update(
        phone.id,
        sub_account_name=h.sub,
        sub_account_id=h.sub_id,
        status=PhoneStatus.ACTIVE,
    )
    repo = ParentalControlsRepository(session, h.account_id)
    repo.create_controls(h.did, h.sub, h.mailbox)
    contact = repo.add_contact(h.did, h.contact, f"Grandma {h.name}")
    repo.update_contact_filtering_id(contact.id, h.filter_id)
    sched = repo.upsert_schedule(h.did, ScheduleType.WEEKDAY, time(7), time(20))
    repo.update_schedule_tc_id(sched.id, h.tc_id)


@dataclass
class Env:
    engine: Engine
    world: VoipMsWorld


def _env(tmp_path, *, delegated: bool) -> Iterator[Env]:
    eng = create_engine(
        f"sqlite:///{tmp_path / 'isolation.db'}",
        connect_args={"check_same_thread": False},
    )
    SQLModel.metadata.create_all(eng)
    with Session(eng) as s:
        for h in HOUSEHOLDS:
            _seed(s, h, delegated=delegated)
        s.commit()

    def _session() -> Iterator[Session]:
        with Session(eng) as s:
            yield s

    world = _world(delegated=delegated)

    app.dependency_overrides[get_session] = _session
    with (
        use_world(world),
        # /api/health's unauthenticated reachability probe: no network.
        patch.object(VoipMsAdapter, "ping", AsyncMock(return_value=True)),
    ):
        yield Env(eng, world)
    eng.dispose()


@pytest.fixture
def shared_env(tmp_path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Env]:
    register_credential_resolver(OperatorResolver())
    register_strategy(ManagedStrategy())
    monkeypatch.setattr(settings, "provisioning_strategy", "managed_test")
    yield from _env(tmp_path, delegated=True)


@pytest.fixture
def dedicated_env(tmp_path) -> Iterator[Env]:
    yield from _env(tmp_path, delegated=False)


def _as(h: Household) -> None:
    app.dependency_overrides[get_current_account_id] = lambda: h.account_id
    app.dependency_overrides[get_current_user_id] = lambda: h.user_id


# --- the routes -----------------------------------------------------------------

Request = tuple[str, str, dict[str, object]]


def _contact_id(env: Env, h: Household) -> uuid.UUID:
    with Session(env.engine) as s:
        return ParentalControlsRepository(s, h.account_id).get_contacts(h.did)[0].id


def _routes(env: Env, h: Household) -> list[Request]:
    """Every provider-reaching route (plus DB-only neighbours), as ``h``."""
    did = h.did
    base = f"/api/v1/phones/{did}"
    schedule = {
        "schedules": [
            {"schedule_type": "weekday", "active_start": "08:00", "active_end": "18:00"}
        ]
    }
    return [
        # health / balance / call history
        ("GET", "/api/health", {}),
        ("GET", "/api/balance", {}),
        ("GET", "/api/calls", {}),
        ("GET", f"/api/calls?did={did}", {}),
        # diagnostics + remediation
        ("GET", "/api/diagnostics", {}),
        ("GET", f"/api/diagnostics?did={did}", {}),
        ("GET", f"/api/diagnostics?account={h.sub}", {}),
        ("GET", "/api/diagnostics/snapshots", {}),
        (
            "GET",
            f"/api/diagnostics/remediate/registration-interval/status?account={h.sub}",
            {},
        ),
        (
            "POST",
            f"/api/diagnostics/remediate/registration-interval?account={h.sub}",
            {},
        ),
        ("POST", f"/api/diagnostics/remediate/parental-controls-sync?did={did}", {}),
        # line directory (WS1 adoption must only ever see this household's DIDs)
        ("GET", "/api/v1/account/dids", {}),
        ("GET", "/api/v1/account/voicemails", {}),
        # parental controls
        ("GET", f"{base}/controls", {}),
        (
            "PUT",
            f"{base}/controls/after-hours",
            {"json": {"after_hours_action": "busy"}},
        ),
        ("PUT", f"{base}/controls/allow-all", {"json": {"allow_all_callers": True}}),
        ("PUT", f"{base}/controls/allow-all", {"json": {"allow_all_callers": False}}),
        (
            "PUT",
            f"{base}/controls/lock-international",
            {"json": {"lock_international": False}},
        ),
        ("PUT", f"{base}/timezone", {"json": {"timezone": "America/Chicago"}}),
        ("GET", f"{base}/timezones", {}),
        ("GET", f"{base}/contacts", {}),
        (
            "POST",
            f"{base}/contacts",
            {"json": {"phone_number": "5550009999", "display_name": "Neighbour"}},
        ),
        (
            "PUT",
            f"{base}/contacts/{_contact_id(env, h)}/emergency",
            {"json": {"emergency": True}},
        ),
        ("PUT", f"{base}/schedule", {"json": schedule}),
        ("DELETE", f"{base}/schedule", {}),
        ("POST", f"{base}/controls/disable", {}),
        ("POST", f"{base}/controls/enable", {"json": {}}),
        ("DELETE", f"{base}/contacts/{_contact_id(env, h)}", {}),
        # wizard (a second line for this household)
        ("POST", "/api/v1/wizard/start", {"json": {"path": "has_hardware"}}),
        ("GET", "/api/v1/wizard/status", {}),
        ("GET", "/api/v1/wizard/servers", {}),
        ("GET", "/api/v1/wizard/locations?country=US", {}),
        ("GET", "/api/v1/wizard/rate-centers?country=US&location=CO", {}),
        (
            "GET",
            "/api/v1/wizard/available-numbers?country=US&location=CO&rate_center=DENVER",
            {},
        ),
        (
            "POST",
            "/api/v1/wizard/create-sub-account",
            {"json": {"username": f"{h.name}two"}},
        ),
        (
            "POST",
            "/api/v1/wizard/purchase-number",
            {"json": {"did": _new_did(h), "billing_type": "per_minute"}},
        ),
        ("GET", "/api/v1/wizard/registration-status", {}),
        ("GET", "/api/v1/wizard/e911-address-types", {}),
        ("GET", "/api/v1/wizard/ata-config", {}),
        ("POST", "/api/v1/wizard/configure-e911", {"json": E911_ADDRESS}),
    ]


E911_ADDRESS = {
    "full_name": "Pat Example",
    "street_number": "100",
    "street_name": "Main St",
    "city": "Denver",
    "state": "CO",
    "zip_code": "80202",
    "email": "pat@example.com",
    "address_type": "APT",
}


def _new_did(h: Household) -> str:
    return "7205550101" if h is ALPHA else "7205550202"


def _provider_state(world: VoipMsWorld, h: Household) -> object:
    """Everything the provider holds for ``h`` (to prove it is untouched)."""
    return copy.deepcopy(
        (
            [d for d in world.dids if d.client == h.client_id],
            [s for s in world.sub_accounts if s.client == h.client_id],
            [m for m in world.mailboxes if m.mailbox == h.mailbox],
            [t for t in world.time_conditions if t.timecondition == h.tc_id],
            [f for f in world.filters if f.did == h.did],
        )
    )


# --- the suite ------------------------------------------------------------------


@pytest.mark.parametrize("caller", HOUSEHOLDS, ids=[h.name for h in HOUSEHOLDS])
def test_every_router_stays_inside_the_callers_household(shared_env, caller):
    env = shared_env
    other = OTHER[caller.name]
    foreign = other.markers()
    other_before = _provider_state(env.world, other)
    _as(caller)

    for method, url, kwargs in _routes(env, caller):
        env.world.clear_calls()
        resp = http.request(method, url, headers=CSRF_HEADERS, **kwargs)
        where = (method, url, resp.status_code, resp.text[:300])
        assert resp.status_code < 300, where

        # (b) no response leaks the other household
        for label, value in foreign.items():
            assert value not in resp.text, (label, *where)

        for name, params in env.world.calls:
            # (c) no provider call names the other household
            for label, value in foreign.items():
                assert all(value not in v for v in params.values()), (
                    label,
                    name,
                    params,
                    *where,
                )
            # (a) every listing is scoped to the caller's client
            assert name not in UNSCOPED_LISTINGS, (name, *where)
            if name in SCOPED_LISTINGS:
                assert params.get("client") == caller.client_id, (name, *where)
            if name == "getDIDsInfo" and "did" not in params:
                assert params.get("client") == caller.client_id, (name, *where)
            if name == "getSubAccounts":
                assert params.get("account"), ("unfiltered getSubAccounts", *where)
            if name in ("createSubAccount", "setSubAccount"):
                # A full replace must keep the line on the caller's client and
                # package, with a billing date the provider accepts.
                assert params["reseller_client"] == caller.client_id
                assert params["reseller_package"] == f"pkg-{caller.name}"
                assert params["reseller_nextbilling"] >= provider_today()
            if name == "orderDID":
                assert (params["account"], params["monthly"]) == (
                    f"100000_{caller.name}two",
                    "2.00",
                )

    # (c) the other household's provider objects are untouched
    assert _provider_state(env.world, other) == other_before


@pytest.mark.parametrize("caller", HOUSEHOLDS, ids=[h.name for h in HOUSEHOLDS])
def test_listings_return_only_the_callers_objects(shared_env, caller):
    _as(caller)
    dids = http.get("/api/v1/account/dids", headers=CSRF_HEADERS).json()
    assert [d["did"] for d in dids] == [caller.did]
    boxes = http.get("/api/v1/account/voicemails", headers=CSRF_HEADERS).json()
    assert [b["mailbox"] for b in boxes] == [caller.mailbox]
    calls = http.get("/api/calls", headers=CSRF_HEADERS).json()
    assert {c["id"] for c in calls["calls"]} == {caller.cdr_in, caller.cdr_out}
    diag = http.get(f"/api/diagnostics?did={caller.did}", headers=CSRF_HEADERS)
    routing = diag.json()["did_routing"]
    # Resolved through the caller's own (stored) time condition.
    assert routing["routes_to_sub_account"] is True


@pytest.mark.parametrize("caller", HOUSEHOLDS, ids=[h.name for h in HOUSEHOLDS])
def test_line_listing_adopts_nothing_of_the_other_household(shared_env, caller):
    other = OTHER[caller.name]
    with Session(shared_env.engine) as s:  # the other's row is gone locally
        for phone in PhoneRepository(s).get_by_account(other.account_id):
            s.delete(phone)
        s.commit()
    _as(caller)
    http.get("/api/v1/account/dids", headers=CSRF_HEADERS)
    with Session(shared_env.engine) as s:
        assert PhoneRepository(s).owners_by_did([other.did]) == {}


@pytest.mark.parametrize("caller", HOUSEHOLDS, ids=[h.name for h in HOUSEHOLDS])
def test_snapshot_is_409_with_zero_provider_calls(shared_env, caller):
    _as(caller)
    for url in (
        "/api/diagnostics/snapshot",
        f"/api/diagnostics/snapshot?did={caller.did}",
        "/api/diagnostics/snapshot/availability",
    ):
        shared_env.world.clear_calls()
        resp = http.get(url, headers=CSRF_HEADERS)
        assert resp.status_code == 409, url
        assert resp.json() == {"detail": "Not available on this deployment"}
        assert shared_env.world.calls == [], url


def test_mailbox_allocation_never_takes_another_households_box(shared_env):
    """Enabling controls on a line with no mailbox of its own: the default
    box number is taken fleet-wide, so another is allocated — and the other
    household's boxes are neither listed nor reused."""
    _as(ALPHA)
    shared_env.world.mailboxes.append(Mailbox("101"))  # bravo-side default box
    with Session(shared_env.engine) as s:
        repo = ParentalControlsRepository(s, ALPHA.account_id)
        controls = repo.get_controls(ALPHA.did)
        assert controls is not None
        s.delete(controls)
        for sched in repo.remove_schedules(ALPHA.did):
            del sched
        s.commit()
    resp = http.post(
        f"/api/v1/phones/{ALPHA.did}/controls/enable", json={}, headers=CSRF_HEADERS
    )
    assert resp.status_code == 200, resp.text
    box = resp.json()["voicemail_id"]
    assert box not in {"101", BRAVO.mailbox, ALPHA.mailbox}
    creates = [p for m, p in shared_env.world.calls if m == "createVoicemail"]
    assert [p["digits"] for p in creates][0] == "101"
    assert creates[-1]["digits"] == box


# --- dedicated-tenancy oracle -----------------------------------------------------


@pytest.mark.parametrize("caller", HOUSEHOLDS, ids=[h.name for h in HOUSEHOLDS])
def test_dedicated_sends_no_scope_parameters(dedicated_env, caller):
    env = dedicated_env
    _as(caller)
    for method, url, kwargs in _routes(env, caller):
        env.world.clear_calls()
        resp = http.request(method, url, headers=CSRF_HEADERS, **kwargs)
        assert resp.status_code < 300, (method, url, resp.text[:300])
        for name, params in env.world.calls:
            assert name not in SCOPED_LISTINGS, (name, url)
            assert "client" not in params, (name, url)
            # A line read back carries VoIP.ms's blank reseller fields and is
            # sent back as read; a dedicated deployment never fills them.
            assert not any(
                k.startswith("reseller_") and v for k, v in params.items()
            ), (name, url)
            if name == "orderDID":
                assert not {"monthly", "setup", "minute"} & set(params), url
    # The snapshot stays available on a dedicated deployment.
    env.world.clear_calls()
    resp = http.get("/api/diagnostics/snapshot/availability", headers=CSRF_HEADERS)
    assert resp.status_code == 204
    assert env.world.calls == []


# --- review regressions (WS6 adversarial review) -----------------------------------


@pytest.mark.parametrize("caller", HOUSEHOLDS, ids=[h.name for h in HOUSEHOLDS])
def test_enable_cannot_take_over_another_households_mailbox(shared_env, caller):
    """Leak 1: a request-supplied voicemail_id must be one of the caller's own
    boxes; another household's box and a nonexistent one are refused alike."""
    other = OTHER[caller.name]
    base = f"/api/v1/phones/{caller.did}/controls"
    _as(caller)
    assert http.post(f"{base}/disable", headers=CSRF_HEADERS).status_code == 200

    answers = []
    for box in (other.mailbox, "mb-nonexistent"):
        shared_env.world.clear_calls()
        resp = http.post(
            f"{base}/enable", json={"voicemail_id": box}, headers=CSRF_HEADERS
        )
        answers.append((resp.status_code, resp.json()))
        assert "setDIDRouting" not in shared_env.world.methods()
    assert answers[0] == answers[1] == (400, {"detail": "Voicemail box not found"})

    with Session(shared_env.engine) as s:
        controls = ParentalControlsRepository(s, caller.account_id).get_controls(
            caller.did
        )
        assert controls is not None
        assert controls.voicemail_id == caller.mailbox
    boxes = http.get("/api/v1/account/voicemails", headers=CSRF_HEADERS).json()
    assert [b["mailbox"] for b in boxes] == [caller.mailbox]

    # The caller's own box is still accepted.
    resp = http.post(
        f"{base}/enable", json={"voicemail_id": caller.mailbox}, headers=CSRF_HEADERS
    )
    assert resp.status_code == 200, resp.text


def _household_user(env: Env) -> tuple[uuid.UUID, str]:
    """A user who is a member of BRAVO (alongside BRAVO's own user)."""
    user_id = uuid.UUID("cccccccc-0000-0000-0000-0000000000c3")
    email = "mover@example.com"
    with Session(env.engine) as s:
        for h in HOUSEHOLDS:
            s.add(Account(id=h.account_id, name=h.name))
            s.add(User(id=h.user_id, email=f"{h.name}@example.com"))
            s.add(AccountMembership(account_id=h.account_id, user_id=h.user_id))
        s.add(User(id=user_id, email=email))
        s.add(AccountMembership(account_id=BRAVO.account_id, user_id=user_id))
        s.commit()
    return user_id, email


def _start_wizard_in_bravo(env: Env, user_id: uuid.UUID) -> None:
    app.dependency_overrides[get_current_account_id] = lambda: BRAVO.account_id
    app.dependency_overrides[get_current_user_id] = lambda: user_id
    for method, url, kwargs in (
        ("POST", "/api/v1/wizard/start", {"json": {"path": "has_hardware"}}),
        ("POST", "/api/v1/wizard/create-sub-account", {"json": {"username": "mover"}}),
        (
            "POST",
            "/api/v1/wizard/purchase-number",
            {"json": {"did": "7205550303", "billing_type": "per_minute"}},
        ),
    ):
        resp = http.request(method, url, headers=CSRF_HEADERS, **kwargs)
        assert resp.status_code == 200, (url, resp.text)


def _assert_no_wizard_in_alpha(env: Env, user_id: uuid.UUID) -> None:
    app.dependency_overrides[get_current_account_id] = lambda: ALPHA.account_id
    app.dependency_overrides[get_current_user_id] = lambda: user_id
    env.world.clear_calls()
    for method, url in (
        ("GET", "/api/v1/wizard/status"),
        ("GET", "/api/v1/wizard/ata-config"),
        ("POST", "/api/v1/wizard/cancel"),
        ("GET", "/api/v1/wizard/registration-status"),
    ):
        resp = http.request(method, url, headers=CSRF_HEADERS)
        assert resp.status_code == 404, (url, resp.text)
        assert "100000_mover" not in resp.text
    assert env.world.calls == []  # no delSubAccount, nothing at all
    assert any(s.account == "100000_mover" for s in env.world.sub_accounts)


def test_accepting_an_invitation_never_carries_the_old_households_wizard(
    shared_env,
):
    """Leak 2: started in BRAVO, joined ALPHA — no session, no provider call."""
    user_id, email = _household_user(shared_env)
    _start_wizard_in_bravo(shared_env, user_id)
    with Session(shared_env.engine) as s:
        invitation = AccountRepository(s).create_invitation(
            ALPHA.account_id, ALPHA.user_id, email
        )
        s.commit()
        invitation_id = invitation.id
    resp = http.post(
        f"/api/account/invitations/{invitation_id}/accept", headers=CSRF_HEADERS
    )
    assert resp.status_code < 300, resp.text
    with Session(shared_env.engine) as s:
        assert WizardRepository(s).get_active_session(user_id, BRAVO.account_id) is None
    _assert_no_wizard_in_alpha(shared_env, user_id)


def test_wizard_session_is_scoped_to_the_household_even_if_left_active(
    shared_env,
):
    """Leak 2, defence in depth: a membership change that bypasses the
    service (the session stays active in BRAVO) still exposes nothing."""
    user_id, _ = _household_user(shared_env)
    _start_wizard_in_bravo(shared_env, user_id)
    with Session(shared_env.engine) as s:
        membership = AccountRepository(s).get_membership_by_user(user_id)
        assert membership is not None
        membership.account_id = ALPHA.account_id
        s.add(membership)
        s.commit()
    _assert_no_wizard_in_alpha(shared_env, user_id)


def test_removing_a_member_deactivates_their_wizard(shared_env):
    user_id, _ = _household_user(shared_env)
    _start_wizard_in_bravo(shared_env, user_id)
    app.dependency_overrides[get_current_user_id] = lambda: BRAVO.user_id
    resp = http.delete(f"/api/account/members/{user_id}", headers=CSRF_HEADERS)
    assert resp.status_code < 300, resp.text
    with Session(shared_env.engine) as s:
        assert WizardRepository(s).get_active_session(user_id, BRAVO.account_id) is None


@pytest.mark.parametrize("caller", HOUSEHOLDS, ids=[h.name for h in HOUSEHOLDS])
def test_numeric_sub_account_id_is_not_an_accepted_identifier(shared_env, caller):
    """Plausible leak 3: only the line name is accepted for a request-supplied
    sub-account — never a numeric id (VoIP.ms reads a numeric
    ``getSubAccounts account=`` as a reseller client)."""
    _as(caller)
    for sub_id in (caller.sub_id, OTHER[caller.name].sub_id):
        for method, url in (
            (
                "GET",
                "/api/diagnostics/remediate/registration-interval/status"
                f"?account={sub_id}",
            ),
            (
                "POST",
                f"/api/diagnostics/remediate/registration-interval?account={sub_id}",
            ),
            ("GET", f"/api/diagnostics?account={sub_id}"),
        ):
            shared_env.world.clear_calls()
            resp = http.request(method, url, headers=CSRF_HEADERS)
            assert resp.status_code == 404, (url, resp.text)
            assert shared_env.world.calls == []

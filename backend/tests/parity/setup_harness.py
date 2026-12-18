"""WS8b-2 setup parity harness (spec §7): drive phone setup and the 911
address over HTTP against the VoIP.ms mock, record what reached the provider
and what was left behind, and compare it with the frozen ``setup-v0``.

It reuses the call-policy harness's pieces (requests, normalisation, the
check) with its own baseline set, seeds, recorders and secret tokens, so the
call-policy recordings and their hashes never change.

- **Seeds.** ``line``: a household with a connected provider account and an
  active setup session at the line step, no phone yet. ``account``: a
  session at the account step (with or without a provider account row).
- **Steps** are requests (recorded) or actions between them (recorded by
  name only): moving the frozen clock, or changing the world or the
  database behind the app's back.
- **Secrets** are replaced with a token per distinct value
  (``<secret#1>``, ``<secret#2>``, … in order of first appearance), across
  responses, stored state (decrypted in the harness first) and world
  objects, so a changed password shows as a changed token and no plaintext
  reaches a baseline. The mock itself still leaves ``password`` out of
  recorded calls; a spy on ``createSubAccount`` records the token of each
  password it receives (spec §7.1).
"""

import json
import re
import uuid
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, SQLModel, create_engine, select

from app.db import get_session
from app.dependencies import (
    get_current_account_id,
    get_current_user_id,
    open_wizard_service,
)
from app.devtools.provider_mocks import ProviderRequest, World
from app.devtools.provider_mocks.faults import EffectKind, Fault, FaultEffect, on
from app.devtools.provider_mocks.voipms.testing import use_world
from app.devtools.provider_mocks.voipms.world import (
    Account,
    Inventory,
    NumberForSale,
    Server,
    SubAccount,
    VoipMsWorld,
)
from app.encryption import decrypt, encrypt
from app.main import app
from app.models.provider import Provider, ProviderAccount
from app.models.wizard import (
    BillingType,
    Phone,
    WizardPath,
    WizardSession,
    WizardStatusResponse,
    WizardStep,
)
from app.repositories.phone import PhoneRepository
from app.repositories.provider_account import ProviderAccountRepository
from app.repositories.voipms.credentials import (
    VoipMsCredentials,
    delegated_credentials_payload,
)
from app.repositories.voipms.scope import DidFees, VoipMsScope
from app.repositories.wizard import (
    PENDING_SUB_ACCOUNT_KEY,
    WizardRepository,
)
from tests.conftest import CSRF_HEADERS
from tests.parity.deviations import SETUP_DEVIATIONS
from tests.parity.harness import (
    ACCOUNT_ID,
    CLIENT,
    HERE,
    PACKAGE,
    SETUP_MODE_PREFIX,
    TENANCIES,
    USER_ID,
    BaselineSet,
    Step,
    normalise,
    regenerate_mode,
)
from tests.test_shared_tenancy_isolation import RESOLVER

# --- the setup baseline set (spec §7.1, §7.3) -----------------------------------

# The set setup parity checks against: ``setup-v0``, or ``setup-v1`` once it
# is recorded under the re-recording rule (spec §7.3).
SETUP_REFERENCE = "setup-v0"


def setup_set(reference: str = SETUP_REFERENCE) -> BaselineSet:
    return BaselineSet(
        v0=HERE / "baseline" / reference,
        current=HERE / "baseline" / "setup-current",
        hashes=HERE / f"{reference}.sha256",
        record_mode=reference,
        deviations=SETUP_DEVIATIONS,
        owns=lambda mode: mode.startswith(SETUP_MODE_PREFIX),
        frozen_message=(
            f"baseline/{reference} is frozen (WS8b-2 spec §7.3): it is recorded "
            "once. Later changes regenerate baseline/setup-current with "
            "REGENERATE_PARITY=setup-D<n>."
        ),
    )


def active_setup_set() -> BaselineSet:
    """The set this run checks against: the one a ``setup-v<n>`` run records
    (the re-recording rule, spec §7.3), otherwise ``SETUP_REFERENCE``."""
    mode = regenerate_mode()
    if mode.removeprefix(SETUP_MODE_PREFIX).startswith("v") and mode != "v0":
        return setup_set(mode)
    return setup_set()


# --- the household and the world ------------------------------------------------

LINE_NAME = "kitchen"  # the name the household asks for
NUMBER = "7205550199"  # the number it buys
OTHER_NUMBER = "7205550198"
THIRD_NUMBER = "7205550197"
SERVER = "denver.voip.ms"
OTHER_SERVER = "seattle.voip.ms"
# Another household on the same provider account (shared tenancy).
NEIGHBOUR_LINE = "100000_neighbour"
NEIGHBOUR_LINE_ID = "77009"
NEIGHBOUR_CLIENT = "client-neighbour"
NEIGHBOUR_ACCOUNT = uuid.UUID("cccccccc-0000-0000-0000-000000000002")
# Typed into the account step (dedicated): what the mock accepts.
API_USER = "kitchen@example.com"
API_PASSWORD = "parity-api-pw"

ADDRESS = {
    "full_name": "Pat Example",
    "street_number": "100",
    "street_name": "Main St",
    "city": "Denver",
    "state": "CO",
    "zip_code": "80202",
    "email": "family@example.com",
    "address_type": "Apartment",
    "address_number": "2B",
}


def _world(tenancy: str, *, checks_credentials: bool) -> VoipMsWorld:
    shared = tenancy == "shared"
    world = VoipMsWorld(
        known_clients={CLIENT, NEIGHBOUR_CLIENT} if shared else set(),
        inventory=Inventory(
            rate_centers={"CO": ["DENVER"]},
            numbers={
                "CO/DENVER": [
                    NumberForSale(NUMBER),
                    NumberForSale(OTHER_NUMBER),
                    NumberForSale(THIRD_NUMBER),
                ]
            },
        ),
        servers=[
            Server("5", "Denver", SERVER),
            Server("9", "Seattle", OTHER_SERVER),
        ],
        account=Account(username=API_USER, password=API_PASSWORD)
        if checks_credentials
        else Account(),
    )
    # Another line on the account (its numbers are not this household's).
    world.sub_accounts.append(
        SubAccount(
            NEIGHBOUR_LINE_ID,
            NEIGHBOUR_LINE,
            NEIGHBOUR_CLIENT if shared else "",
            package="pkg-neighbour" if shared else "",
        )
    )
    if shared:
        world.balances[CLIENT] = "10.00"
        world.balances[NEIGHBOUR_CLIENT] = "10.00"
    return world


# --- scenarios -------------------------------------------------------------------


@dataclass(frozen=True)
class Act:
    """Something done between requests, behind the app's back (recorded by
    name only)."""

    name: str
    do: Callable[["Env"], None]


Item = Step | Act


@dataclass(frozen=True)
class SetupScenario:
    name: str
    steps: Sequence[Item]
    setup: Sequence[Item] = ()
    # ``line``: at the line step with a connected account. ``account``: at
    # the account step; ``connected`` says whether a provider row exists.
    seed: str = "line"
    connected: bool = True
    faults: Sequence[Fault] = ()
    tenancies: Sequence[str] = TENANCIES


# --- environment -----------------------------------------------------------------


@dataclass
class Env:
    tenancy: str
    engine: Engine
    world: VoipMsWorld
    http: TestClient
    freeze: Callable[[datetime], None]
    now: datetime
    allocated: list[str] = field(default_factory=list)
    # Every password createSubAccount received, in order.
    create_passwords: list[str] = field(default_factory=list)
    # Passwords a step planted (a pending line from an earlier request), so
    # the record shows whether the app reused one or made a fresh one.
    planted_passwords: list[str] = field(default_factory=list)
    # Faults armed by a step (``arm``), recorded with the scenario's own.
    armed: list[int] = field(default_factory=list)

    def session(self) -> Session:
        return Session(self.engine)

    def advance(self, delta: timedelta) -> None:
        self.now += delta
        self.freeze(self.now)

    def wizard_session_id(self) -> uuid.UUID:
        with self.session() as s:
            ws = s.exec(
                select(WizardSession).where(
                    WizardSession.account_id == ACCOUNT_ID,
                    WizardSession.is_active.is_(True),  # type: ignore[union-attr]
                )
            ).one()
            return ws.id

    def set_pending_order(self, did: str) -> None:
        with self.session() as s:
            WizardRepository(s).set_pending_did_order(
                self.wizard_session_id(),
                did,
                billing_type=BillingType.PER_MINUTE.value,
                friendly_name="",
            )
            s.commit()

    def set_pending_line(self, username: str, password: str) -> None:
        self.planted_passwords.append(password)
        with self.session() as s:
            WizardRepository(s).set_pending_sub_account(
                self.wizard_session_id(),
                {"username": username, "encrypted_password": encrypt(password)},
            )
            s.commit()

    def line_name(self) -> str:
        """The household's line, as the session recorded it."""
        with self.session() as s:
            ws = s.get(WizardSession, self.wizard_session_id())
            assert ws is not None
            return str((ws.step_data or {})["sub_account"]["sub_account_name"])

    def give_number_to_other_household(self, did: str) -> None:
        with self.session() as s:
            other = ProviderAccountRepository(s).create(
                NEIGHBOUR_ACCOUNT, Provider.VOIPMS, encrypted_credentials=""
            )
            PhoneRepository(s).create(
                NEIGHBOUR_ACCOUNT,
                did,
                BillingType.PER_MINUTE,
                provider_account_id=other.id,
            )
            s.commit()


def _delegated_blob() -> str:
    return encrypt(
        delegated_credentials_payload(
            RESOLVER,
            VoipMsScope(
                client_id=CLIENT,
                package_id=PACKAGE,
                did_fees=DidFees(monthly="2.00", setup="0.00", minute="0.01"),
            ),
        )
    )


def _seed(session: Session, tenancy: str, scenario: SetupScenario) -> None:
    if scenario.connected:
        blob = (
            _delegated_blob()
            if tenancy == "shared"
            else VoipMsCredentials(API_USER, API_PASSWORD).to_encrypted()
        )
        ProviderAccountRepository(session).create(
            ACCOUNT_ID, Provider.VOIPMS, encrypted_credentials=blob
        )
    wizard = WizardRepository(session)
    ws = wizard.create_session(USER_ID, ACCOUNT_ID, WizardPath.HAS_HARDWARE)
    wizard.advance_step(ws.id, WizardStep.WELCOME, step_data={"completed_at": ""})
    step = WizardStep.ACCOUNT_CONNECTION
    if scenario.seed == "line":
        wizard.advance_step(
            ws.id, WizardStep.ACCOUNT_CONNECTION, step_data={"completed_at": ""}
        )
        step = WizardStep.SUB_ACCOUNT
    wizard.set_current_step(ws.id, step)


# A route only parity mounts (S19): core has no HTTP route for
# ``complete_account_connection``; extensions reach it in-process.
COMPLETE_CONNECTION = "/api/v1/_parity/complete-account-connection"
_parity_router = APIRouter()


@_parity_router.post(COMPLETE_CONNECTION, response_model=WizardStatusResponse)
async def _complete_account_connection(
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[uuid.UUID, Depends(get_current_user_id)],
    account_id: Annotated[uuid.UUID, Depends(get_current_account_id)],
) -> WizardStatusResponse:
    row = session.exec(
        select(ProviderAccount).where(ProviderAccount.account_id == account_id)
    ).one()
    async with open_wizard_service(session) as service:
        return await service.complete_account_connection(user_id, account_id, row.id)


@contextmanager
def _parity_routes() -> Iterator[None]:
    before = list(app.router.routes)
    app.include_router(_parity_router)
    try:
        yield
    finally:
        app.router.routes[:] = before
        app.openapi_schema = None


@contextmanager
def setup_environment(
    tmp_path: Path,
    tenancy: str,
    scenario: SetupScenario,
    freeze: Callable[[datetime], None],
    now: datetime,
) -> Iterator[Env]:
    engine = create_engine(
        f"sqlite:///{tmp_path / f'setup-{tenancy}.db'}",
        connect_args={"check_same_thread": False},
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        _seed(s, tenancy, scenario)
        s.commit()

    def _session() -> Iterator[Session]:
        with Session(engine) as s:
            yield s

    world = _world(tenancy, checks_credentials=not scenario.connected)
    env = Env(
        tenancy,
        engine,
        world,
        TestClient(app, raise_server_exceptions=False),
        freeze,
        now,
    )

    allocate = world.next_id

    def next_id() -> str:
        value = allocate()
        env.allocated.append(value)
        return value

    world.next_id = next_id  # type: ignore[method-assign]

    # The password spy: a fault that changes nothing (no delay, no other
    # effect, never exhausted) but sees each request first. It is armed
    # before the scenario's own faults and is not part of the record.
    def spy(_world: World, request: ProviderRequest) -> None:
        password = request.params.get("password")
        if isinstance(password, str):
            env.create_passwords.append(password)

    world.faults.add(
        on(
            "createSubAccount",
            effect=FaultEffect(kind=EffectKind.LATENCY, ms=0),
            times=None,
        ),
        before=spy,
    )

    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[get_current_account_id] = lambda: ACCOUNT_ID
    app.dependency_overrides[get_current_user_id] = lambda: USER_ID
    try:
        with use_world(world), _parity_routes():
            yield env
    finally:
        env.http.close()
        for dependency in (get_session, get_current_account_id, get_current_user_id):
            app.dependency_overrides.pop(dependency, None)
        engine.dispose()


# --- running and recording -------------------------------------------------------


def send(env: Env, step: Step) -> tuple[int, Any]:
    path = step.path.format(number=NUMBER)
    response = env.http.request(step.method, path, json=step.body, headers=CSRF_HEADERS)
    try:
        body = response.json() if response.content else None
    except ValueError:
        body = response.text
    return response.status_code, body


def _do(env: Env, item: Item) -> tuple[int, Any]:
    if isinstance(item, Act):
        item.do(env)
        return 0, None
    return send(env, item)


def run(env: Env, scenario: SetupScenario) -> dict[str, Any]:
    """Run the scenario in ``env`` and return its (unnormalised) record."""
    for item in scenario.setup:
        status, body = _do(env, item)
        assert status < 300, f"setup {item} failed: {status} {body}"
    env.armed[:] = [env.world.faults.add(f) for f in scenario.faults]
    env.create_passwords.clear()

    steps: list[dict[str, Any]] = []
    for item in scenario.steps:
        env.world.clear_calls()
        if isinstance(item, Act):
            item.do(env)
            steps.append(
                {"action": item.name, "calls": [[m, p] for m, p in env.world.calls]}
            )
            continue
        status, body = send(env, item)
        steps.append(
            {
                "request": f"{item.method} {item.path}",
                "body": item.body,
                "status": status,
                "response": body,
                "calls": [[m, p] for m, p in env.world.calls],
            }
        )

    by_id = {a.id: a for a in env.world.faults.armed()}
    faults = [
        {"fault": by_id[i].fault.model_dump(mode="json"), "fired": by_id[i].fired}
        for i in env.armed
    ]
    return {
        "scenario": scenario.name,
        "tenancy": env.tenancy,
        "deviations": [],
        "steps": steps,
        "faults": faults,
        "create_passwords": list(env.create_passwords),
        "planted_passwords": list(env.planted_passwords),
        "state": _stored_state(env),
        "world": _world_objects(env.world),
    }


def unfired(record: dict[str, Any]) -> list[dict[str, Any]]:
    return [f for f in record["faults"] if f["fired"] != f["fault"]["times"]]


def _plain_secret(value: object) -> str:
    """A stored secret as the harness records it: decrypted, so the token
    names the value and not a ciphertext that differs every run."""
    return decrypt(value) if isinstance(value, str) and value else ""


def _step_data(raw: dict[str, Any]) -> dict[str, Any]:
    data = json.loads(json.dumps(raw))
    for step in data.values():
        if isinstance(step, dict) and "encrypted_sub_account_password" in step:
            step["sub_account_password"] = _plain_secret(
                step.pop("encrypted_sub_account_password")
            )
    pending = data.get(PENDING_SUB_ACCOUNT_KEY)
    if isinstance(pending, dict) and "encrypted_password" in pending:
        pending["password"] = _plain_secret(pending.pop("encrypted_password"))
    return data


def _stored_state(env: Env) -> dict[str, Any]:
    """The household's setup rows (setup-only: the call-policy recorder is
    not touched, so its records and hashes stay as they are)."""
    with env.session() as s:
        sessions = s.exec(
            select(WizardSession)
            .where(WizardSession.account_id == ACCOUNT_ID)
            .order_by(WizardSession.created_at)  # type: ignore[arg-type]
        ).all()
        phones = s.exec(
            select(Phone).where(Phone.account_id == ACCOUNT_ID).order_by(Phone.did)  # type: ignore[arg-type]
        ).all()
        dids = {p.id: p.did for p in phones}
        return {
            "provider_accounts": len(
                s.exec(
                    select(ProviderAccount).where(
                        ProviderAccount.account_id == ACCOUNT_ID
                    )
                ).all()
            ),
            "sessions": [
                {
                    "active": ws.is_active,
                    "current_step": str(ws.current_step),
                    "phone": dids.get(ws.phone_id) if ws.phone_id else None,
                    "step_data": _step_data(ws.step_data or {}),
                }
                for ws in sessions
            ],
            "phones": [
                {
                    "did": p.did,
                    "friendly_name": p.friendly_name,
                    "line_id": p.sub_account_id,
                    "line_name": p.sub_account_name,
                    "line_password": _plain_secret(p.encrypted_sub_account_password),
                    "pop_server": p.pop_server,
                    "billing_type": None
                    if p.billing_type is None
                    else str(p.billing_type),
                    "status": str(p.status),
                    "e911_configured": p.e911_configured,
                    "activated": p.activated_at is not None,
                }
                for p in phones
            ],
        }


def _world_objects(world: VoipMsWorld) -> dict[str, Any]:
    return {
        "lines": [
            {
                "id": s.id,
                "account": s.account,
                "client": s.client,
                "callerid_number": s.callerid_number,
                "max_expiry": s.max_expiry,
                "package": s.package,
                "nextbilling": s.nextbilling,
                "settings": dict(sorted(s.settings.items())),
                "password": s.password,
            }
            for s in world.sub_accounts
        ],
        "dids": [
            {
                "did": d.did,
                "routing": d.routing,
                "client": d.client,
                "pop": d.pop,
                "billing_type": d.billing_type,
            }
            for d in world.dids
        ],
        "e911": {did: dict(sorted(a.items())) for did, a in sorted(world.e911.items())},
    }


# --- secrets ---------------------------------------------------------------------


def _secrets(record: dict[str, Any], env: Env) -> list[str]:
    """Every password the scenario saw: each line's at the provider, each
    sent to createSubAccount, each typed into a request, and each stored
    (already decrypted)."""
    found = {s.password for s in env.world.sub_accounts}
    found |= set(env.create_passwords)
    found |= set(env.planted_passwords)
    for step in record["steps"]:
        for key, value in (step.get("body") or {}).items():
            if "password" in key and isinstance(value, str):
                found.add(value)
    state = record["state"]
    for p in state["phones"]:
        found.add(p["line_password"])
    for ws in state["sessions"]:
        for step in ws["step_data"].values():
            if isinstance(step, dict):
                found.add(str(step.get("sub_account_password", "")))
                found.add(str(step.get("password", "")))
    return sorted((s for s in found if s), key=len, reverse=True)


def tokenise(record: dict[str, Any], secrets: Sequence[str]) -> dict[str, Any]:
    """Replace each secret with ``<secret#n>``, numbered by first appearance
    in the (key-sorted) record."""
    text = json.dumps(record, sort_keys=True)
    if secrets:
        names: dict[str, str] = {}
        pattern = re.compile("|".join(re.escape(json.dumps(s)[1:-1]) for s in secrets))

        def name(match: re.Match[str]) -> str:
            value = match.group(0)
            if value not in names:
                names[value] = f"<secret#{len(names) + 1}>"
            return names[value]

        text = pattern.sub(name, text)
    tokenised: dict[str, Any] = json.loads(text)
    return tokenised


_TOKEN = re.compile(r"<secret#\d+>")


def untokenised_passwords(record: object, key: str = "") -> list[str]:
    """Paths of password fields holding anything but a token or nothing: a
    secret the harness did not know of would otherwise reach a baseline."""
    if isinstance(record, dict):
        return [
            f"{k}/{path}" if path else str(k)
            for k, v in record.items()
            for path in untokenised_passwords(v, str(k))
        ]
    if isinstance(record, list):
        return [p for item in record for p in untokenised_passwords(item, key)]
    if "password" in key and isinstance(record, str) and record:
        return [] if _TOKEN.fullmatch(record) else [""]
    return []


def record_of(env: Env, scenario: SetupScenario) -> dict[str, Any]:
    raw = run(env, scenario)
    record = normalise(tokenise(raw, _secrets(raw, env)), env.allocated)
    leaked = untokenised_passwords(record)
    assert not leaked, f"password fields not tokenised: {leaked}"
    return record


# --- request shorthands ----------------------------------------------------------


def create_line(
    username: str | None = LINE_NAME, pop_server: str | None = SERVER
) -> Step:
    body: dict[str, Any] = {"friendly_name": "Kitchen"}
    if username is not None:
        body["username"] = username
    if pop_server is not None:
        body["pop_server"] = pop_server
    return Step("POST", "/api/v1/wizard/create-sub-account", body)


def purchase(did: str = NUMBER, billing: str = "per_minute") -> Step:
    return Step(
        "POST",
        "/api/v1/wizard/purchase-number",
        {"did": did, "billing_type": billing},
    )


CONFIRM_ORDER = Step("POST", "/api/v1/wizard/confirm-number-order")
ATA_CONFIG = Step("GET", "/api/v1/wizard/ata-config")
ATA_COMPLETE = Step("POST", "/api/v1/wizard/ata-complete")
E911_TYPES = Step("GET", "/api/v1/wizard/e911-address-types")
REGISTRATION = Step("GET", "/api/v1/wizard/registration-status")
COMPLETE = Step("POST", "/api/v1/wizard/complete")
CANCEL = Step("POST", "/api/v1/wizard/cancel")
SERVERS = Step("GET", "/api/v1/wizard/servers")
LOCATIONS = Step("GET", "/api/v1/wizard/locations?country=US")
RATE_CENTERS = Step("GET", "/api/v1/wizard/rate-centers?country=US&location=CO")
NUMBERS = Step(
    "GET",
    "/api/v1/wizard/available-numbers?country=US&location=CO&rate_center=DENVER",
)
STATUS = Step("GET", "/api/v1/wizard/status")
ADAPTER_SETTINGS = Step("GET", "/api/v1/phones/{number}/adapter-settings")
SETTINGS_E911 = Step("GET", "/api/v1/phones/{number}/e911")


def configure_e911(**changes: str) -> Step:
    return Step("POST", "/api/v1/wizard/configure-e911", {**ADDRESS, **changes})


def settings_e911(**changes: str) -> Step:
    return Step("PUT", "/api/v1/phones/{number}/e911", {**ADDRESS, **changes})


def connect(password: str) -> Step:
    return Step(
        "POST",
        "/api/v1/wizard/connect-account",
        {"api_username": API_USER, "api_password": password},
    )


def arm(fault: Fault, why: str) -> Act:
    """Arm ``fault`` at this point of the scenario (it is recorded with the
    scenario's faults)."""
    return Act(f"arm: {why}", lambda env: env.armed.append(env.world.faults.add(fault)))


def advance(minutes: int) -> Act:
    return Act(
        f"clock +{minutes} min", lambda env: env.advance(timedelta(minutes=minutes))
    )

"""WS8b parity harness (spec §8): drive the parental-controls API over HTTP
against the VoIP.ms mock, record what reached the provider and what was left
behind, and compare it with a frozen baseline.

One household per environment, in one of two tenancies:

- ``dedicated``: the household's own VoIP.ms credentials (self-host);
- ``shared``: a delegated row scoped to a reseller client (WS6).

A scenario's **setup** runs through the same API and is not recorded; its
``prepare`` hook then changes the world or the database behind the app's back
(a stale handle, a hand-made filter); its faults are armed; and only its
**steps** are recorded. Recording a step keeps the provider calls it made (as
``(method, params)``, secrets already removed by the mock), its HTTP status
and body. After the last step the household's stored state and its provider
objects are recorded.

Normalisation keeps the record stable across runs: uuids and timestamps are
replaced, and every identifier the mock allocated during the scenario is
named ``<id#n>`` in the order it first appears in the record.
"""

import hashlib
import json
import os
import re
import uuid
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import time
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, SQLModel, create_engine, select

from app.db import get_session
from app.dependencies import get_current_account_id, get_current_user_id
from app.devtools.provider_mocks.faults import Fault
from app.devtools.provider_mocks.voipms.testing import use_world
from app.devtools.provider_mocks.voipms.world import (
    Did,
    Mailbox,
    SubAccount,
    VoipMsWorld,
)
from app.encryption import encrypt
from app.main import app
from app.models.parental_controls import (
    AllowedContact,
    ParentalControls,
    PhoneSchedule,
    ScheduleType,
)
from app.models.provider import Provider
from app.models.wizard import BillingType, PhoneStatus
from app.repositories.phone import PhoneRepository
from app.repositories.provider_account import ProviderAccountRepository
from app.repositories.voipms.credentials import (
    VoipMsCredentials,
    delegated_credentials_payload,
)
from app.repositories.voipms.scope import DidFees, VoipMsScope
from tests.conftest import CSRF_HEADERS
from tests.fakes.memory_provider import (
    MEMORY,
    MemoryProviderExtension,
    MemoryProviderState,
)
from tests.parity.deviations import DEVIATIONS
from tests.test_shared_tenancy_isolation import RESOLVER

HERE = Path(__file__).parent
V0 = HERE / "baseline" / "v0"
CURRENT = HERE / "baseline" / "current"
V0_HASHES = HERE / "v0.sha256"

TENANCIES = ("dedicated", "shared")

# The household.
ACCOUNT_ID = uuid.UUID("cccccccc-0000-0000-0000-000000000001")
USER_ID = uuid.UUID("cccccccc-0000-0000-0000-0000000000c1")
DID = "3035550100"
SUB = "100000_kitchen"
SUB_ID = "77001"
CLIENT = "client-kitchen"
PACKAGE = "pkg-kitchen"

# Numbers and windows the scenarios use.
GRANDMA = "3035551111"
DOCTOR = "3035552222"
WEEKDAY = {"schedule_type": "weekday", "active_start": "07:00", "active_end": "20:00"}
WEEKEND = {"schedule_type": "weekend", "active_start": "09:00", "active_end": "21:00"}
OVERNIGHT = {
    "schedule_type": "weekday",
    "active_start": "19:00",
    "active_end": "07:00",
}


# --- scenarios -----------------------------------------------------------------


@dataclass(frozen=True)
class Step:
    """One HTTP request. ``path`` is relative to ``/api/v1/phones/{did}``
    unless it starts with ``/``; ``{contact0}``, ``{contact1}`` … name the
    household's contacts in the order they were added."""

    method: str
    path: str
    body: dict[str, Any] | None = None


Prepare = Callable[["Env"], None]


@dataclass(frozen=True)
class Scenario:
    name: str
    steps: Sequence[Step]
    setup: Sequence[Step] = ()
    # Mailboxes in the world before setup. ``boxes`` are the household's own:
    # under shared tenancy each is the voicemail of another of the
    # household's numbers, which is how a scoped listing knows it is theirs.
    # ``foreign_boxes`` belong to someone else on the same provider account
    # (shared tenancy only: in a dedicated account every box is the
    # household's). Foreign boxes take the low numbers, from 101.
    boxes: int = 1
    foreign_boxes: int = 0
    prepare: Prepare | None = None
    faults: Sequence[Fault] = ()
    tenancies: Sequence[str] = TENANCIES


# --- environment ---------------------------------------------------------------


@dataclass
class Env:
    tenancy: str
    engine: Engine
    world: VoipMsWorld
    http: TestClient
    allocated: list[str] = field(default_factory=list)
    # The memory provider's state when the household is on it (WS8b §9.2);
    # ``world`` is then unused.
    memory: MemoryProviderState | None = None

    def session(self) -> Session:
        return Session(self.engine)

    def contact_ids(self) -> list[str]:
        with self.session() as s:
            rows = s.exec(
                select(AllowedContact)
                .where(AllowedContact.did == DID)
                .order_by(AllowedContact.created_at)  # type: ignore[arg-type]
            ).all()
            return [str(c.id) for c in rows]

    def set_contact_ref(self, index: int, ref: str) -> None:
        with self.session() as s:
            contact = s.get(AllowedContact, uuid.UUID(self.contact_ids()[index]))
            assert contact is not None
            contact.provider_ref = ref
            s.add(contact)
            s.commit()

    def contact_ref(self, index: int) -> str:
        with self.session() as s:
            contact = s.get(AllowedContact, uuid.UUID(self.contact_ids()[index]))
            assert contact is not None
            return contact.provider_ref

    def set_schedule_ref(self, kind: ScheduleType, ref: str) -> None:
        with self.session() as s:
            row = s.exec(
                select(PhoneSchedule).where(
                    PhoneSchedule.did == DID, PhoneSchedule.schedule_type == kind
                )
            ).one()
            row.provider_ref = ref
            s.add(row)
            s.commit()


def _world(tenancy: str, boxes: int, foreign_boxes: int) -> VoipMsWorld:
    shared = tenancy == "shared"
    client = CLIENT if shared else ""
    world = VoipMsWorld(known_clients={CLIENT} if shared else set())
    world.dids.append(Did(DID, f"account:{SUB}", client))
    world.sub_accounts.append(
        SubAccount(
            SUB_ID,
            SUB,
            client,
            callerid_number=DID,
            package=PACKAGE if shared else "",
            settings={"lock_international": "1"},
        )
    )
    for n in range(foreign_boxes):
        world.mailboxes.append(Mailbox(str(101 + n), f"Neighbour box {n + 1}"))
    for n in range(boxes):
        box = str(101 + foreign_boxes + n)
        world.mailboxes.append(Mailbox(box, f"Box {n + 1}"))
        if shared:
            # Another of the household's numbers, sending its calls to the box.
            world.dids.append(Did(f"30355502{n:02d}", f"vm:{box}", client))
    if shared:
        world.balances[CLIENT] = "10.00"
    return world


def _seed(session: Session, tenancy: str, provider: str = Provider.VOIPMS) -> None:
    if provider == MEMORY:
        blob = ""
    elif tenancy == "shared":
        blob = encrypt(
            delegated_credentials_payload(
                RESOLVER,
                VoipMsScope(
                    client_id=CLIENT,
                    package_id=PACKAGE,
                    did_fees=DidFees(monthly="2.00", setup="0.00", minute="0.01"),
                ),
            )
        )
    else:
        blob = VoipMsCredentials("kitchen@example.com", "pw").to_encrypted()
    pa = ProviderAccountRepository(session).create(
        ACCOUNT_ID, provider, encrypted_credentials=blob
    )
    phones = PhoneRepository(session)
    phone = phones.create(
        ACCOUNT_ID, DID, BillingType.PER_MINUTE, provider_account_id=pa.id
    )
    phones.update(
        phone.id,
        sub_account_name=SUB,
        sub_account_id=SUB_ID,
        status=PhoneStatus.ACTIVE,
    )


@contextmanager
def environment(
    tmp_path: Path,
    tenancy: str,
    boxes: int,
    foreign_boxes: int = 0,
    *,
    memory: MemoryProviderState | None = None,
) -> Iterator[Env]:
    """One household on a fresh database. With ``memory``, its number is on
    the memory provider (registered by a test extension, as an outside
    package would); otherwise on the VoIP.ms mock in ``tenancy``."""
    engine = create_engine(
        f"sqlite:///{tmp_path / f'parity-{tenancy}.db'}",
        connect_args={"check_same_thread": False},
    )
    SQLModel.metadata.create_all(engine)
    if memory is not None:
        memory.voicemails[:] = [str(101 + n) for n in range(boxes)]
        MemoryProviderExtension(memory).register(app)
    with Session(engine) as s:
        _seed(s, tenancy, MEMORY if memory is not None else Provider.VOIPMS)
        s.commit()

    def _session() -> Iterator[Session]:
        with Session(engine) as s:
            yield s

    world = _world(tenancy, boxes, foreign_boxes)
    env = Env(
        tenancy,
        engine,
        world,
        TestClient(app, raise_server_exceptions=False),
        memory=memory,
    )

    # Name every identifier the mock hands out, in allocation order.
    allocate = world.next_id

    def next_id() -> str:
        value = allocate()
        env.allocated.append(value)
        return value

    world.next_id = next_id  # type: ignore[method-assign]

    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[get_current_account_id] = lambda: ACCOUNT_ID
    app.dependency_overrides[get_current_user_id] = lambda: USER_ID
    try:
        with use_world(world):
            yield env
    finally:
        env.http.close()
        for dependency in (get_session, get_current_account_id, get_current_user_id):
            app.dependency_overrides.pop(dependency, None)
        engine.dispose()


# --- running and recording -----------------------------------------------------


def send(env: Env, step: Step) -> tuple[int, Any]:
    ids = {f"contact{i}": cid for i, cid in enumerate(env.contact_ids())}
    path = step.path.format(did=DID, **ids)
    if not path.startswith("/"):
        path = f"/api/v1/phones/{DID}/{path}"
    response = env.http.request(step.method, path, json=step.body, headers=CSRF_HEADERS)
    try:
        body = response.json() if response.content else None
    except ValueError:
        body = response.text
    return response.status_code, body


def run(env: Env, scenario: Scenario) -> dict[str, Any]:
    """Run the scenario in ``env`` and return its (unnormalised) record."""
    for step in scenario.setup:
        status, body = send(env, step)
        assert status < 300, f"setup {step} failed: {status} {body}"
    if scenario.prepare is not None:
        scenario.prepare(env)
    armed = [env.world.faults.add(f) for f in scenario.faults]

    steps = []
    for step in scenario.steps:
        env.world.clear_calls()
        status, body = send(env, step)
        steps.append(
            {
                "request": f"{step.method} {step.path}",
                "body": step.body,
                "status": status,
                "response": body,
                "calls": [[m, p] for m, p in env.world.calls],
            }
        )

    faults = []
    by_id = {a.id: a for a in env.world.faults.armed()}
    for fault_id in armed:
        a = by_id[fault_id]
        faults.append(
            {
                "fault": a.fault.model_dump(mode="json"),
                "fired": a.fired,
            }
        )
    return {
        "scenario": scenario.name,
        "tenancy": env.tenancy,
        "deviations": [],
        "steps": steps,
        "faults": faults,
        "state": _stored_state(env),
        "world": _world_objects(env.world),
    }


def unfired(record: dict[str, Any]) -> list[dict[str, Any]]:
    """Faults that did not fire exactly ``times`` times (spec §8.1)."""
    return [f for f in record["faults"] if f["fired"] != f["fault"]["times"]]


def _stored_state(env: Env) -> dict[str, Any]:
    with env.session() as s:
        controls = s.exec(
            select(ParentalControls).where(ParentalControls.did == DID)
        ).first()
        contacts = s.exec(
            select(AllowedContact)
            .where(AllowedContact.did == DID)
            .order_by(AllowedContact.created_at)  # type: ignore[arg-type]
        ).all()
        schedules = s.exec(
            select(PhoneSchedule)
            .where(PhoneSchedule.did == DID)
            .order_by(PhoneSchedule.schedule_type)  # type: ignore[arg-type]
        ).all()
        return {
            "controls": None
            if controls is None
            else {
                "enabled": controls.enabled,
                "line": controls.sub_account_id,
                "voicemail": controls.voicemail_id,
                "allow_all_callers": controls.allow_all_callers,
                "after_hours_action": str(controls.after_hours_action),
                "lock_international": controls.lock_international,
                "timezone": controls.timezone,
            },
            "contacts": [
                {
                    "number": c.phone_number,
                    "label": c.display_name,
                    "emergency": c.emergency,
                    "provider_ref": c.provider_ref,
                }
                for c in contacts
            ],
            "schedules": [
                {
                    "kind": str(w.schedule_type),
                    "start": _hhmm(w.active_start),
                    "end": _hhmm(w.active_end),
                    "provider_ref": w.provider_ref,
                }
                for w in schedules
            ],
        }


def _hhmm(t: time) -> str:
    return t.strftime("%H:%M")


def _world_objects(world: VoipMsWorld) -> dict[str, Any]:
    return {
        "dids": [{"did": d.did, "routing": d.routing} for d in world.dids],
        "filters": sorted(
            (
                {
                    "id": f.filtering,
                    "callerid": f.callerid,
                    "did": f.did,
                    "routing": f.routing,
                    "note": f.note,
                }
                for f in world.filters
            ),
            key=lambda f: (f["callerid"], f["did"], f["id"]),
        ),
        "time_conditions": sorted(
            (
                {
                    "id": tc.timecondition,
                    "name": tc.name,
                    "routing_match": tc.routing_match,
                    "routing_nomatch": tc.routing_nomatch,
                    "starthour": tc.starthour,
                    "startminute": tc.startminute,
                    "endhour": tc.endhour,
                    "endminute": tc.endminute,
                    "weekdaystart": tc.weekdaystart,
                    "weekdayend": tc.weekdayend,
                }
                for tc in world.time_conditions
            ),
            key=lambda tc: (tc["name"], tc["id"]),
        ),
        "mailboxes": sorted(m.mailbox for m in world.mailboxes),
        "lines": [
            {
                "account": s.account,
                "lock_international": s.settings.get("lock_international", ""),
            }
            for s in world.sub_accounts
        ],
    }


# --- normalisation ---------------------------------------------------------------

_UUID = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE
)
_TIMESTAMP = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})?"
)


def normalise(record: dict[str, Any], allocated: Sequence[str]) -> dict[str, Any]:
    """Replace uuids, timestamps and mock-allocated ids with stable names."""
    text = json.dumps(record, sort_keys=True)
    text = _TIMESTAMP.sub("<ts>", text)
    text = _symbolic(text, _UUID, "uuid")
    if allocated:
        ids = "|".join(
            re.escape(a) for a in sorted(set(allocated), key=len, reverse=True)
        )
        text = _symbolic(text, re.compile(rf"(?<!\d)(?:{ids})(?!\d)"), "id")
    normalised: dict[str, Any] = json.loads(text)
    return normalised


def _symbolic(text: str, pattern: re.Pattern[str], kind: str) -> str:
    names: dict[str, str] = {}

    def name(match: re.Match[str]) -> str:
        value = match.group(0)
        if value not in names:
            names[value] = f"<{kind}#{len(names) + 1}>"
        return names[value]

    return pattern.sub(name, text)


# --- baseline storage and the check (spec §8.3) ------------------------------------


V0_FROZEN = (
    "baseline/v0 is frozen (spec §8.1): it is recorded once, at P1. Later "
    "phases regenerate baseline/current with REGENERATE_PARITY=D<n>."
)

# Modes that belong to the setup baseline (WS8b-2): ``setup-v0`` and
# ``setup-v1`` record it, ``setup-D<n>`` cites one of its deviations. The
# call-policy set ignores them, and the setup set ignores every other mode,
# so one ``REGENERATE_PARITY`` never touches the other set's files.
SETUP_MODE_PREFIX = "setup-"


@dataclass(frozen=True)
class BaselineSet:
    """One frozen recording and its working copy (WS8b-2 spec §7.1).

    ``record_mode`` is the ``REGENERATE_PARITY`` value that records ``v0``
    (refused while ``hashes`` exists); a mode ``owns`` says whether a
    ``REGENERATE_PARITY`` value is this set's to act on; ``deviations`` maps
    each reviewed deviation's mode to its description."""

    v0: Path
    current: Path
    hashes: Path
    record_mode: str
    deviations: dict[str, str]
    owns: Callable[[str], bool]
    frozen_message: str


def call_policy_set() -> BaselineSet:
    """The WS8b-1 call-policy set, read from the module's names when called
    (the baseline's own tests point them at a scratch directory)."""
    return BaselineSet(
        v0=V0,
        current=CURRENT,
        hashes=V0_HASHES,
        record_mode="v0",
        deviations=DEVIATIONS,
        owns=lambda mode: not mode.startswith(SETUP_MODE_PREFIX),
        frozen_message=V0_FROZEN,
    )


def regenerate_mode() -> str:
    return os.environ.get("REGENERATE_PARITY", "")


def baseline_path(root: Path, tenancy: str, name: str) -> Path:
    return root / tenancy / f"{name}.json"


def _read(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    data: dict[str, Any] = json.loads(path.read_text())
    return data


def _write(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")


def _body(record: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in record.items() if k != "deviations"}


def check(record: dict[str, Any], baseline: BaselineSet | None = None) -> None:
    """Compare a normalised record with the baseline, or regenerate it.
    ``baseline`` defaults to the call-policy set."""
    base = baseline if baseline is not None else call_policy_set()
    tenancy, name = record["tenancy"], record["scenario"]
    current_path = baseline_path(base.current, tenancy, name)
    v0_path = baseline_path(base.v0, tenancy, name)
    mode = regenerate_mode()
    if not base.owns(mode):
        mode = ""  # another set's recording or deviation: only check this one

    if mode == base.record_mode:
        # v0 is recorded once (P1); conftest refuses to start a v0 run over
        # an existing baseline, and this refuses to write over a frozen one.
        assert not base.hashes.exists(), base.frozen_message
        _write(v0_path, record)
        _write(current_path, record)
        return

    current = _read(current_path)
    if mode:
        if mode not in base.deviations:
            raise AssertionError(
                f"REGENERATE_PARITY={mode} is not a reviewed deviation "
                f"(tests/parity/deviations.py)"
            )
        v0 = _read(v0_path)
        if v0 is not None and _body(v0) == _body(record):
            # Back to v0: nothing left to cite.
            _write(current_path, {**record, "deviations": []})
        elif current is None or _body(current) != _body(record):
            cited = sorted({*(current or {}).get("deviations", []), mode})
            _write(current_path, {**record, "deviations": cited})
        return

    assert current is not None, (
        f"no baseline for {tenancy}/{name}; record one with REGENERATE_PARITY"
    )
    assert _body(record) == _body(current), (
        f"{tenancy}/{name} differs from its baseline; if the difference is a "
        f"reviewed deviation, regenerate with REGENERATE_PARITY=D<n>"
    )
    v0 = _read(v0_path)
    if v0 is None or _body(v0) != _body(current):
        cited = current.get("deviations", [])
        assert cited, f"{tenancy}/{name} differs from v0 but cites no deviation"
        unknown = [d for d in cited if d not in base.deviations]
        assert not unknown, f"{tenancy}/{name} cites unknown deviations {unknown}"


def v0_hashes(root: Path | None = None) -> dict[str, str]:
    """``relative path → sha256`` for every file under a set's ``v0``
    (default: the call-policy ``baseline/v0``)."""
    root = V0 if root is None else root
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*.json"))
    }


def write_v0_hashes(base_sha: str, baseline: BaselineSet | None = None) -> None:
    base = baseline if baseline is not None else call_policy_set()
    lines = [f"base {base_sha}"]
    lines += [f"{digest}  {path}" for path, digest in v0_hashes(base.v0).items()]
    base.hashes.write_text("\n".join(lines) + "\n")


def read_v0_hashes(hashes: Path | None = None) -> tuple[str, dict[str, str]]:
    base, entries = "", {}
    for line in (V0_HASHES if hashes is None else hashes).read_text().splitlines():
        if line.startswith("base "):
            base = line.removeprefix("base ")
        elif line:
            digest, path = line.split("  ", 1)
            entries[path] = digest
    return base, entries

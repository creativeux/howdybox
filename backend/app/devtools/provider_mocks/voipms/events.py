"""VoIP.ms events and settings: what happens at VoIP.ms without an API call.

``POST /_mock/events/registration`` (an adapter registers or drops off),
``POST /_mock/events/call`` (a call is made or received, which becomes a call
record) and ``PUT /_mock/settings``. A scenario's ``app_seed`` uses the same
events after the wizard; there a missing line or number is the one the
wizard made.
"""

from datetime import datetime, timedelta
from typing import Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    model_validator,
)

from app.devtools.provider_mocks import EventError, MockEvent, MockSettings, World
from app.devtools.provider_mocks.voipms.world import (
    DEFAULT_REGISTER_IP,
    VoipMsWorld,
)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RegistrationEvent(_Strict):
    """The line ``account`` (default: the only line) registers or not."""

    account: str | None = None
    registered: bool
    server_name: str = ""
    register_ip: str = DEFAULT_REGISTER_IP


class CallEvent(_Strict):
    """A call on the number ``did`` (default: the only number).

    ``callerid`` is the other party: who called (incoming) or who was called
    (outgoing). ``at`` (UTC) or ``ago_minutes`` say when; neither: now.
    ``account`` is the line (default: the line the number rings).
    """

    did: str | None = None
    callerid: str = Field(min_length=1)
    direction: Literal["incoming", "outgoing"] = "incoming"
    disposition: Literal["ANSWERED", "NOANSWER", "BUSY", "FAILED"] = "ANSWERED"
    seconds: int = Field(default=30, ge=0)
    at: AwareDatetime | None = None
    ago_minutes: int | None = Field(default=None, ge=0)
    account: str | None = None

    @model_validator(mode="after")
    def _one_time(self) -> Self:
        if self.at is not None and self.ago_minutes is not None:
            raise ValueError("give at or ago_minutes, not both")
        return self


class SettingsUpdate(_Strict):
    """``auto_register_after_seconds``: a new line registers this long after
    it is created (``null``: never on its own)."""

    auto_register_after_seconds: float | None = Field(ge=0)


def _world(world: World) -> VoipMsWorld:
    if not isinstance(world, VoipMsWorld):
        raise TypeError("a VoIP.ms event needs a VoipMsWorld")
    return world


def _only(kind: str, values: list[str]) -> str:
    if len(values) != 1:
        raise EventError(
            f"there are {len(values)} {kind}s: name one"
            if values
            else f"there is no {kind} yet"
        )
    return values[0]


def _line(world: VoipMsWorld, account: str | None) -> str:
    lines = [s.account for s in world.sub_accounts]
    if account is None:
        return _only("line", lines)
    if account not in lines:
        raise EventError(f"no line {account!r}")
    return account


def apply_registration(world: World, event: BaseModel) -> JsonValue:
    w, e = _world(world), RegistrationEvent.model_validate(event)
    account = _line(w, e.account)
    if e.registered:
        w.register_line(account, server_name=e.server_name, register_ip=e.register_ip)
    else:
        w.unregister_line(account)
    return {"account": account, "registered": e.registered}


def _routed_line(world: VoipMsWorld, did: str) -> str:
    routing = next(d.routing for d in world.dids if d.did == did)
    if routing.startswith("account:"):
        return routing.removeprefix("account:")
    return _line(world, None)


def apply_call(world: World, event: BaseModel) -> JsonValue:
    w, e = _world(world), CallEvent.model_validate(event)
    numbers = [d.did for d in w.dids]
    did = _only("number", numbers) if e.did is None else e.did
    if did not in numbers:
        raise EventError(f"no number {did!r} in the account")
    account = _line(w, e.account) if e.account else _routed_line(w, did)
    at: datetime = e.at or w.clock.now()
    if e.ago_minutes is not None:
        at = w.clock.now() - timedelta(minutes=e.ago_minutes)
    incoming = e.direction == "incoming"
    cdr = w.add_call(
        callerid=e.callerid if incoming else did,
        destination=did if incoming else e.callerid,
        direction=e.direction,
        disposition=e.disposition,
        seconds=e.seconds,
        at=at,
        account=account,
        client=w.client_for_sub_account(account),
    )
    return {"uniqueid": cdr.uniqueid, "at": cdr.at.isoformat()}


def apply_settings(world: World, update: BaseModel) -> JsonValue:
    w, s = _world(world), SettingsUpdate.model_validate(update)
    w.auto_register_after = s.auto_register_after_seconds
    return {"auto_register_after_seconds": w.auto_register_after}


EVENTS = {
    "registration": MockEvent("registration", RegistrationEvent, apply_registration),
    "call": MockEvent("call", CallEvent, apply_call),
}
SETTINGS = MockSettings(SettingsUpdate, apply_settings)

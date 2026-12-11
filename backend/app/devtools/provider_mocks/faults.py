"""Faults: declared misbehaviour, applied by the engine.

A fault has three independent parts and a selector:

- ``match``: which calls it applies to (named operations, every read or every
  write, or every call);
- ``apply``: whether the call still changes the provider's state before the
  effect (``True`` models "it happened, but the answer was lost");
- ``effect``: what the caller sees instead of the normal answer;
- ``times`` (``None``: every matching call) after skipping ``after`` matches.

Faults are data, so a scenario file or the control API can declare them. A
test may also attach a ``before`` hook, run just before the matched call with
the parsed request, to change the world mid-call; hooks are code and cannot
be sent over HTTP.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

if TYPE_CHECKING:
    from app.devtools.provider_mocks import ProviderRequest, World


class OperationKind(StrEnum):
    READ = "read"
    WRITE = "write"


class EffectKind(StrEnum):
    REPLY = "reply"  # the normal answer (a ``before`` hook may still run)
    STATUS = "status"  # a provider error status
    LATENCY = "latency"  # the normal answer, ``ms`` late
    HANG = "hang"  # no answer
    DROP = "drop"  # connection cut mid-answer
    HTTP = "http"  # an HTTP error status
    EMPTY = "empty"  # an empty body
    INVALID_JSON = "invalid_json"  # a body that is not JSON


class FaultMatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operations: list[str] | None = None
    kind: OperationKind | None = None
    all: bool = False

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        chosen = [self.operations is not None, self.kind is not None, self.all]
        if sum(chosen) != 1:
            raise ValueError("match needs exactly one of operations, kind or all")
        return self

    def matches(self, operation: str, kind: OperationKind) -> bool:
        if self.all:
            return True
        if self.kind is not None:
            return self.kind == kind
        return operation in (self.operations or [])


class FaultEffect(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: EffectKind
    status: str | None = None
    message: str = ""
    ms: int | None = Field(default=None, ge=0)
    code: int | None = Field(default=None, ge=400, le=599)

    @model_validator(mode="after")
    def _fields_for_kind(self) -> Self:
        needs = {
            EffectKind.STATUS: ("status", self.status),
            EffectKind.LATENCY: ("ms", self.ms),
            EffectKind.HTTP: ("code", self.code),
        }
        if self.kind in needs:
            name, value = needs[self.kind]
            if value is None:
                raise ValueError(f"a {self.kind} effect needs {name}")
        return self


class Fault(BaseModel):
    model_config = ConfigDict(extra="forbid")

    match: FaultMatch
    apply: bool = False
    effect: FaultEffect
    times: int | None = Field(default=1, ge=1)
    after: int = Field(default=0, ge=0)


BeforeHook = Callable[["World", "ProviderRequest"], None]


@dataclass
class ArmedFault:
    id: int
    fault: Fault
    before: BeforeHook | None = None
    seen: int = 0
    fired: int = 0

    @property
    def exhausted(self) -> bool:
        return self.fault.times is not None and self.fired >= self.fault.times


@dataclass
class Taken:
    """The faults one call met: latency summed, at most one other effect, and
    the ``before`` hooks of every fault that fired, in order."""

    latency_ms: int = 0
    fault: ArmedFault | None = None
    before: list[BeforeHook] = field(default_factory=list)


class FaultEngine:
    """The faults armed on one world, matched in the order they were added."""

    def __init__(self) -> None:
        self._armed: list[ArmedFault] = []
        self._next_id = 1

    def add(self, fault: Fault, *, before: BeforeHook | None = None) -> int:
        armed = ArmedFault(id=self._next_id, fault=fault, before=before)
        self._next_id += 1
        self._armed.append(armed)
        return armed.id

    def remove(self, fault_id: int) -> bool:
        kept = [a for a in self._armed if a.id != fault_id]
        removed = len(kept) != len(self._armed)
        self._armed = kept
        return removed

    def clear(self) -> None:
        self._armed.clear()

    def armed(self) -> list[ArmedFault]:
        return list(self._armed)

    def take(self, operation: str, kind: OperationKind) -> Taken:
        """What applies to this call, counting each fault used.

        Faults are tried in the order they were added. Latency adds up and
        does not stop the search: a slow-reads fault never hides a later
        fault on one of those reads. Any other effect is the call's answer,
        and the search stops there."""
        taken = Taken()
        for armed in self._armed:
            if armed.exhausted or not armed.fault.match.matches(operation, kind):
                continue
            armed.seen += 1
            if armed.seen <= armed.fault.after:
                continue
            armed.fired += 1
            if armed.before is not None:
                taken.before.append(armed.before)
            if armed.fault.effect.kind == EffectKind.LATENCY:
                taken.latency_ms += armed.fault.effect.ms or 0
                continue
            taken.fault = armed
            break
        return taken


# --- shorthands for tests and scenario code ----------------------------------


def on(
    *operations: str,
    effect: FaultEffect,
    apply: bool = False,
    times: int | None = 1,
    after: int = 0,
) -> Fault:
    """A fault on the named operations."""
    return Fault(
        match=FaultMatch(operations=list(operations)),
        effect=effect,
        apply=apply,
        times=times,
        after=after,
    )


def reply() -> FaultEffect:
    return FaultEffect(kind=EffectKind.REPLY)


def status(value: str, message: str = "") -> FaultEffect:
    return FaultEffect(kind=EffectKind.STATUS, status=value, message=message)


def latency(ms: int) -> FaultEffect:
    return FaultEffect(kind=EffectKind.LATENCY, ms=ms)


def hang() -> FaultEffect:
    return FaultEffect(kind=EffectKind.HANG)


def drop() -> FaultEffect:
    return FaultEffect(kind=EffectKind.DROP)


def http(code: int) -> FaultEffect:
    return FaultEffect(kind=EffectKind.HTTP, code=code)


def empty() -> FaultEffect:
    return FaultEffect(kind=EffectKind.EMPTY)


def invalid_json() -> FaultEffect:
    return FaultEffect(kind=EffectKind.INVALID_JSON)

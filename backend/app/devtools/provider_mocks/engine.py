"""The one entry point for every mocked call, from every front end."""

import logging
import time
from dataclasses import dataclass

from app.devtools.provider_mocks import (
    Operation,
    ProviderMock,
    ProviderRequest,
    World,
)
from app.devtools.provider_mocks.faults import ArmedFault, EffectKind
from app.devtools.provider_mocks.outcome import (
    Drop,
    EmptyBody,
    Hang,
    HttpStatus,
    InvalidJson,
    Outcome,
    ProviderStatus,
    Reply,
    StatusError,
    outcome_label,
)
from app.devtools.provider_mocks.plugins import operations_for

# One line per call: provider, operation, outcome, time. Never parameters,
# credentials, numbers, addresses or names; an operation the mock does not
# serve is logged as ``unknown`` (its name came from the caller).
logger = logging.getLogger("app.devtools.provider_mocks.calls")


@dataclass(frozen=True)
class _Decision:
    outcome: Outcome
    delay_ms: int = 0


class MockEngine:
    """Serves one provider's calls against one world.

    Per call, under the world's lock: record it (secrets dropped), check the
    credentials, find a fault, run its ``before`` hook, run the handler (or
    not, per the fault) and decide the outcome. Waiting (latency) happens
    after the lock is released; ``Hang`` is left to the front end.
    """

    def __init__(self, mock: ProviderMock, world: World) -> None:
        self.mock = mock
        self.world = world

    async def handle(self, request: ProviderRequest) -> Outcome:
        started = time.perf_counter()
        outcome = await self._handle(request)
        logger.info(
            "provider_mock provider=%s operation=%s outcome=%s duration_ms=%d",
            self.mock.slug,
            request.operation
            if request.operation in operations_for(self.mock)
            else "unknown",
            outcome_label(outcome),
            round((time.perf_counter() - started) * 1000),
        )
        return outcome

    async def _handle(self, request: ProviderRequest) -> Outcome:
        world = self.world
        async with world.lock.get():
            record = world.call_log.record(
                request.operation, request.params, world.clock.now()
            )
            try:
                decision = self._decide(world, request)
            except BaseException as exc:
                record.outcome = f"error:{type(exc).__name__}"
                raise
            record.outcome = outcome_label(decision.outcome)
        if decision.delay_ms:
            await world.clock.sleep(decision.delay_ms / 1000)
        return decision.outcome

    def replace_world(self, world: World) -> None:
        """Serve later calls from ``world`` (calls in flight finish on the
        world they started on)."""
        self.world = world

    def _decide(self, world: World, request: ProviderRequest) -> _Decision:
        refused = self.mock.check_credentials(world, request)
        if refused is not None:
            return _Decision(StatusError(*refused))
        operation = operations_for(self.mock).get(request.operation)
        if operation is None:
            return _Decision(
                StatusError(*self.mock.unknown_operation(request.operation))
            )
        armed = world.faults.take(operation.name, operation.kind)
        if armed is not None and armed.before is not None:
            armed.before(world, request)
        if armed is None:
            return _Decision(_run(operation, world, request))
        return _with_fault(armed, operation, world, request)


def _run(operation: Operation, world: World, request: ProviderRequest) -> Outcome:
    try:
        return Reply(operation.handler(world, request))
    except ProviderStatus as exc:
        return StatusError(exc.status, exc.message)


def _with_fault(
    armed: ArmedFault, operation: Operation, world: World, request: ProviderRequest
) -> _Decision:
    fault = armed.fault
    effect = fault.effect
    if effect.kind == EffectKind.REPLY:
        return _Decision(_run(operation, world, request))
    if effect.kind == EffectKind.LATENCY:
        return _Decision(_run(operation, world, request), effect.ms or 0)
    if fault.apply:
        _run(operation, world, request)
    return _Decision(
        _replacement(effect.kind, effect.status, effect.message, effect.code)
    )


def _replacement(
    kind: EffectKind, status: str | None, message: str, code: int | None
) -> Outcome:
    match kind:
        case EffectKind.STATUS:
            return StatusError(status or "", message)
        case EffectKind.HTTP:
            return HttpStatus(code or 500)
        case EffectKind.EMPTY:
            return EmptyBody()
        case EffectKind.INVALID_JSON:
            return InvalidJson()
        case EffectKind.HANG:
            return Hang()
        case EffectKind.DROP:
            return Drop()
    raise AssertionError(f"unhandled effect {kind}")

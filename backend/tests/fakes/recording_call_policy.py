"""A ``CallPolicyRepository`` that records what the service asks for
(WS8b §9.1).

The service tests assert on ``desired``, ``current`` and ``change`` per
operation; the provider calls each one turns into are the adapter's tests'
business (``test_voipms_call_policy.py``).
"""

import uuid
from dataclasses import dataclass, field, replace

from app.models.call_policy import (
    CallPolicy,
    LineAttachment,
    PolicyApplyError,
    PolicyAspect,
    PolicyChange,
    PolicyHandles,
)
from app.providers.base import (
    AccountSnapshotSource,
    BoundProvider,
    ProviderCapabilities,
)
from app.repositories.protocols import (
    BalanceRepository,
    CallPolicyRepository,
    CdrRepository,
    DiagnosticsRepository,
    LineDirectoryRepository,
    ParentalControlsProviderRepository,
    RemediationRepository,
    WizardProviderRepository,
)

LINE = "100000_line"
BOX = "101"


@dataclass(frozen=True)
class Call:
    method: str  # "attach_line" | "apply" | "reconcile"
    desired: CallPolicy | None = None
    current: PolicyHandles | None = None
    change: PolicyChange | None = None
    requested_voicemail: str | None = None
    recorded_voicemail: str | None = None


@dataclass
class RecordingCallPolicy(CallPolicyRepository):
    """Records every call. By default ``attach_line`` answers ``LINE`` and
    ``BOX`` and the writes answer ``ref-<n>`` for every handle they had none
    for. ``fail_next`` makes the next write raise; ``attach_error`` makes
    ``attach_line`` raise."""

    calls: list[Call] = field(default_factory=list)
    attachment: LineAttachment = field(
        default_factory=lambda: LineAttachment(LINE, BOX)
    )
    attach_error: Exception | None = None
    _failure: PolicyApplyError | Exception | None = None
    _next_ref: int = 0

    def fail_next(self, error: PolicyApplyError | Exception) -> None:
        self._failure = error

    @property
    def writes(self) -> list[Call]:
        return [c for c in self.calls if c.method != "attach_line"]

    async def attach_line(
        self,
        number: str,
        *,
        requested_voicemail: str | None,
        recorded_voicemail: str | None,
    ) -> LineAttachment:
        self.calls.append(
            Call(
                "attach_line",
                requested_voicemail=requested_voicemail,
                recorded_voicemail=recorded_voicemail,
            )
        )
        if self.attach_error is not None:
            raise self.attach_error
        if requested_voicemail is not None:
            return replace(self.attachment, voicemail_ref=requested_voicemail)
        if recorded_voicemail:
            return replace(self.attachment, voicemail_ref=recorded_voicemail)
        return self.attachment

    async def apply(
        self, desired: CallPolicy, current: PolicyHandles, change: PolicyChange
    ) -> PolicyHandles:
        self.calls.append(Call("apply", desired, current, change))
        return self._answer(desired, current, change)

    async def reconcile(
        self, desired: CallPolicy, current: PolicyHandles
    ) -> PolicyHandles:
        self.calls.append(Call("reconcile", desired, current))
        return self._answer(desired, current)

    def _ref(self) -> str:
        self._next_ref += 1
        return f"ref-{self._next_ref}"

    def _answer(
        self,
        desired: CallPolicy,
        current: PolicyHandles,
        change: PolicyChange | None = None,
    ) -> PolicyHandles:
        """As the contract asks: ``reconcile`` (``change`` None) makes every
        desired row; ``apply`` touches only what ``change`` names and answers
        the rest as they are. Turned off, nothing new is made and the
        windows go."""
        if self._failure is not None:
            failure, self._failure = self._failure, None
            raise failure
        if not desired.enabled:
            return PolicyHandles(
                dict(current.contacts), dict.fromkeys(current.windows, "")
            )
        touched = {c.contact_id for c in desired.contacts}
        hours = True
        if change is not None:
            touched = set(change.contacts)
            hours = PolicyAspect.HOURS in change.aspects
        wanted = {c.contact_id for c in desired.contacts}
        contacts = {
            k: ref
            for k, ref in current.contacts.items()
            if k in wanted or k not in touched
        }
        for c in desired.contacts:
            if c.contact_id in touched and not contacts.get(c.contact_id):
                contacts[c.contact_id] = self._ref()
        windows = dict(current.windows)
        if hours:
            windows = {
                w.kind: current.windows.get(w.kind) or self._ref()
                for w in desired.windows
            }
        return PolicyHandles(contacts, windows)


class RecordingBoundProvider(BoundProvider):
    """A bound provider whose only repository is a ``RecordingCallPolicy``."""

    def __init__(
        self,
        policy: RecordingCallPolicy | None = None,
        *,
        stores_rules: bool = True,
    ) -> None:
        self.capabilities = ProviderCapabilities(
            account_snapshot=False, shared_tenancy=False, stores_rules=stores_rules
        )
        self.provider_account_id = uuid.uuid4()
        self.recorder = policy or RecordingCallPolicy()
        self.closed = 0

    def call_policy(self) -> CallPolicyRepository:
        return self.recorder

    def cdr(self) -> CdrRepository:
        raise NotImplementedError

    def balance(self) -> BalanceRepository:
        raise NotImplementedError

    def line_directory(self) -> LineDirectoryRepository:
        raise NotImplementedError

    def diagnostics(self) -> DiagnosticsRepository:
        raise NotImplementedError

    def parental_controls(self) -> ParentalControlsProviderRepository:
        raise NotImplementedError

    def provisioning(self) -> WizardProviderRepository:
        raise NotImplementedError

    def _remediation_repository(self) -> RemediationRepository:
        raise NotImplementedError

    def _account_snapshot_source(self) -> AccountSnapshotSource:
        raise NotImplementedError

    async def close(self) -> None:
        self.closed += 1

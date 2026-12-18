"""An in-memory call-time provider (WS8b §9.2).

``MemoryAdapter`` (slug ``"memory"``) models a provider that decides each
call as it arrives instead of holding rules: it returns ``""`` for every
handle and keeps only the last policy a write succeeded with, which a real
one would run ``decide`` over at call time (§3.7, §3.8). A test extension
registers it through ``register_provider``, as an outside package would.

Only what parental controls need is implemented; every other repository
raises ``NotImplementedError``.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field

from fastapi import FastAPI
from sqlmodel import Session

from app.models.call_policy import (
    CallPolicy,
    LineAttachment,
    PolicyApplyError,
    PolicyChange,
    PolicyHandles,
)
from app.models.line_provisioning import LineProfile
from app.models.parental_controls import (
    MultipleVoicemailsError,
    UnknownVoicemailError,
    VoicemailOption,
)
from app.models.provider import ProviderAccount
from app.models.provisioning import ProviderTenancy
from app.providers.base import (
    AccountSnapshotSource,
    BoundProvider,
    ConnectionSummary,
    ProviderAdapter,
    ProviderCapabilities,
    VerifiedConnection,
)
from app.providers.registry import register_provider
from app.repositories.protocols import (
    BalanceRepository,
    CallPolicyRepository,
    CdrRepository,
    DiagnosticsRepository,
    LineDirectoryRepository,
    ProviderLookupError,
    RemediationRepository,
    WizardProviderRepository,
)

MEMORY = "memory"
MEMORY_CAPABILITIES = ProviderCapabilities(
    account_snapshot=False,
    shared_tenancy=True,
    stores_rules=False,
    registration_tuning=False,
)
# The box a household with none gets.
FIRST_BOX = "101"


@dataclass
class MemoryProviderState:
    """What the memory provider holds for one test: the household's boxes,
    a log of contract calls, an armed failure, and ``held``, the last policy
    a write succeeded with. A call-time provider decides each call from what
    it holds (it may ignore ``change`` and keep ``desired``, §3.3), so
    ``held`` is what callers get, whatever the database says.
    """

    voicemails: list[str] = field(default_factory=lambda: [FIRST_BOX])
    calls: list[str] = field(default_factory=list)
    held: CallPolicy | None = None
    _failure: Exception | None = None

    def fail_next(self, cause: Exception | None = None) -> None:
        """The next ``apply`` or ``reconcile`` raises ``PolicyApplyError``."""
        self._failure = cause or ProviderLookupError(
            "upstream", "memory: injected failure"
        )

    def take_failure(self) -> Exception | None:
        failure, self._failure = self._failure, None
        return failure


def _blank(desired: CallPolicy, current: PolicyHandles) -> PolicyHandles:
    """``""`` for every key of ``current`` and every desired row."""
    return PolicyHandles(
        contacts={
            **dict.fromkeys(current.contacts, ""),
            **{c.contact_id: "" for c in desired.contacts},
        },
        windows={
            **dict.fromkeys(current.windows, ""),
            **{w.kind: "" for w in desired.windows},
        },
    )


class MemoryCallPolicy(CallPolicyRepository):
    def __init__(self, state: MemoryProviderState) -> None:
        self._state = state

    async def attach_line(
        self,
        number: str,
        *,
        requested_voicemail: str | None,
        recorded_voicemail: str | None,
    ) -> LineAttachment:
        self._state.calls.append("attach_line")
        boxes = self._state.voicemails
        if requested_voicemail is not None:
            if requested_voicemail not in boxes:
                raise UnknownVoicemailError()
            return LineAttachment(number, requested_voicemail)
        if recorded_voicemail:
            return LineAttachment(number, recorded_voicemail)
        if not boxes:
            boxes.append(FIRST_BOX)
            return LineAttachment(number, FIRST_BOX)
        if len(boxes) == 1:
            return LineAttachment(number, boxes[0])
        raise MultipleVoicemailsError(
            [VoicemailOption(mailbox=b, name=f"Box {b}") for b in boxes]
        )

    async def apply(
        self, desired: CallPolicy, current: PolicyHandles, change: PolicyChange
    ) -> PolicyHandles:
        self._state.calls.append("apply")
        return self._answer(desired, current)

    async def reconcile(
        self, desired: CallPolicy, current: PolicyHandles
    ) -> PolicyHandles:
        self._state.calls.append("reconcile")
        return self._answer(desired, current)

    def _answer(self, desired: CallPolicy, current: PolicyHandles) -> PolicyHandles:
        failure = self._state.take_failure()
        if failure is not None:
            # Nothing changed: ``held`` stays as it was.
            blank = dict.fromkeys(current.contacts, "")
            windows = dict.fromkeys(current.windows, "")
            raise PolicyApplyError(PolicyHandles(blank, windows), (), failure)
        self._state.held = desired
        return _blank(desired, current)


# The memory provider's adapter settings: no STUN server (spec §8.2).
MEMORY_LINE_PROFILE = LineProfile(
    stun_server=None, nat_traversal="Keep-Alive", random_ports=True
)


class MemoryBoundProvider(BoundProvider):
    def __init__(
        self,
        account: ProviderAccount,
        state: MemoryProviderState,
        line_profile: LineProfile = MEMORY_LINE_PROFILE,
    ) -> None:
        self.capabilities = MEMORY_CAPABILITIES
        self.line_profile = line_profile
        self.provider_account_id = account.id
        self._state = state
        self.closed = 0

    def call_policy(self) -> CallPolicyRepository:
        return MemoryCallPolicy(self._state)

    def cdr(self) -> CdrRepository:
        raise NotImplementedError

    def balance(self) -> BalanceRepository:
        raise NotImplementedError

    def line_directory(self) -> LineDirectoryRepository:
        raise NotImplementedError

    def diagnostics(self) -> DiagnosticsRepository:
        raise NotImplementedError

    def provisioning(self) -> WizardProviderRepository:
        raise NotImplementedError

    def _remediation_repository(self) -> RemediationRepository:
        raise AssertionError("gated by registration_tuning=False")

    def _account_snapshot_source(self) -> AccountSnapshotSource:
        raise AssertionError("gated by account_snapshot=False")

    async def close(self) -> None:
        self.closed += 1


class MemoryAdapter(ProviderAdapter):
    slug = MEMORY
    capabilities = MEMORY_CAPABILITIES
    line_profile = MEMORY_LINE_PROFILE

    def __init__(self, state: MemoryProviderState) -> None:
        self.state = state

    def bind(
        self,
        session: Session,
        account: ProviderAccount,
        *,
        tenancy: ProviderTenancy,
    ) -> BoundProvider:
        return MemoryBoundProvider(account, self.state, self.line_profile)

    async def verify_connection(self, raw: Mapping[str, str]) -> VerifiedConnection:
        raise NotImplementedError

    async def check_connection(
        self,
        session: Session,
        account: ProviderAccount,
        *,
        tenancy: ProviderTenancy,
    ) -> None:
        return None

    def describe_connection(self, account: ProviderAccount) -> ConnectionSummary:
        return ConnectionSummary(label="Memory provider")

    async def ping(self) -> bool:
        return True


@dataclass
class MemoryProviderExtension:
    """A test extension that adds the memory provider, the way an outside
    package registers an adapter from its ``register(app)``."""

    state: MemoryProviderState
    name: str = "memory-provider-test"

    def register(self, app: FastAPI) -> None:
        register_provider(MemoryAdapter(self.state))

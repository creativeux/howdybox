"""HowdyBox-owned repository contracts (provider-agnostic).

Services depend on these abstract base classes, never on a concrete provider
repository or client. Each provider supplies a subclass that translates its own
source content into HowdyBox domain models.

These are ``abc.ABC`` interfaces, not ``typing.Protocol``: a provider repository
must explicitly subclass and implement every ``@abstractmethod``, or Python
refuses to instantiate it (``TypeError``). That makes the contract enforced at
runtime — and therefore by the test suite — not merely checked by an external
type checker.
"""

from abc import ABC, abstractmethod
from typing import Literal

from app.models.balance import AccountBalance
from app.models.call_policy import (
    CallPolicy,
    LineAttachment,
    PolicyChange,
    PolicyHandles,
)
from app.models.cdr import CallRecord
from app.models.diagnostics import LineDiagnostics
from app.models.parental_controls import DIDOption, ProviderLine, VoicemailOption
from app.models.remediation import MaxExpiryOutcome
from app.models.wizard import (
    AvailableNumber,
    DIDOrderResult,
    E911Address,
    E911AddressType,
    LocationOption,
    ProvisionedDID,
    RateCenterOption,
    RegistrationStatusResponse,
    ServerOption,
    SubAccountCreateResult,
)

# Why a provider read failed, in HowdyBox terms — so the router can map to the
# right HTTP status/message without importing provider exception types.
ProviderErrorKind = Literal["timeout", "unreachable", "upstream"]

# Backwards-compatible alias: CDR shipped with this name first.
CallLookupErrorKind = ProviderErrorKind


class ProviderLookupError(Exception):
    """Raised by a repository when a provider read fails.

    Wraps provider-specific failures (each adapter classifies its own
    exceptions) so they never cross into a service or router as provider types.
    """

    def __init__(self, kind: ProviderErrorKind, detail: str = "") -> None:
        self.kind = kind
        # Short, safe diagnostic from the adapter (for logs only, never shown
        # to users), e.g. ``"setCallerIDFiltering: invalid_did"``.
        self.detail = detail
        super().__init__(f"provider lookup failed: {kind}")


class ProviderWriteUnconfirmedError(Exception):
    """A provider write was sent but its outcome could not be confirmed.

    Raised by a repository when the provider answered a create/buy with an
    indeterminate result (timeout, empty body, 5xx) and reading provider state
    did not show the object — or the read-back itself failed. Nothing is
    persisted on a guess; the caller may re-submit (a number order re-runs the
    read-back before ordering). Deliberately *not* a ``ProviderLookupError``:
    it maps to a 503, not the generic upstream 502.
    """

    def __init__(self) -> None:
        super().__init__("provider write unconfirmed")


class E911WriteUnconfirmedError(ProviderWriteUnconfirmedError):
    """A 911 address write whose outcome is unknown: the address on file may
    be the old one or the new one. Never retried by the repository (starting
    911 service is billed)."""


class NumberOrderUnconfirmedError(ProviderWriteUnconfirmedError):
    """A number order whose outcome could not be confirmed. Distinct so the
    response can tell the user it is still being confirmed (the order is
    checked first and never placed twice)."""


class CallLookupError(ProviderLookupError):
    """Provider read failure specific to CDR lookups.

    Subclasses ``ProviderLookupError`` so routers may catch either; kept as a
    distinct type because the CDR vertical shipped with it.
    """


class CdrRepository(ABC):
    """Fetches call records for a line, already translated to HowdyBox UTC
    domain models. Implementations are provider-scoped and own their client."""

    @abstractmethod
    async def fetch_calls(
        self,
        *,
        date_from: str,
        date_to: str,
        did: str | None,
        line: str | None = None,
    ) -> list[CallRecord]:
        """Return all calls for ``did`` (or the whole account if ``None``) in
        ``[date_from, date_to]``, merged and normalized to UTC. Unsorted and
        unfiltered by disposition — those are HowdyBox concerns. ``line`` is
        the provider line ``did`` belongs to, when HowdyBox knows it; without
        it the implementation works it out. Raises ``CallLookupError`` on
        source failure."""
        ...

    @abstractmethod
    async def close(self) -> None: ...


class BalanceRepository(ABC):
    """Fetches the account balance as a HowdyBox domain model.
    Implementations are provider-scoped and own their client."""

    @abstractmethod
    async def fetch_balance(self) -> AccountBalance:
        """Return the current account balance. Raises ``ProviderLookupError`` on
        source failure."""
        ...

    @abstractmethod
    async def close(self) -> None: ...


class LineDirectoryRepository(ABC):
    """Lists the lines (DIDs) and voicemail boxes available on the account, as
    HowdyBox selection options. Implementations are provider-scoped."""

    @abstractmethod
    async def list_dids(self) -> list[DIDOption]:
        """Return all DIDs as selection options. Raises ``ProviderLookupError``
        on source failure."""
        ...

    async def list_lines(self) -> list[ProviderLine]:
        """Return all DIDs with the routed sub-account where derivable. Raises
        ``ProviderLookupError`` on source failure. The default derives from
        ``list_dids`` with no sub-account; providers override it."""
        return [
            ProviderLine(did=o.did, description=o.description)
            for o in await self.list_dids()
        ]

    @abstractmethod
    async def list_voicemails(self) -> list[VoicemailOption]:
        """Return all voicemail boxes as selection options. Raises
        ``ProviderLookupError`` on source failure."""
        ...

    @abstractmethod
    async def close(self) -> None: ...


class DiagnosticsRepository(ABC):
    """Fetches provider-derived line diagnostics, translated to HowdyBox domain
    models. Implementations are provider-scoped and own their client.

    Best-effort by contract: a partial provider failure degrades individual
    fields (e.g. registration UNKNOWN) rather than raising, mirroring the live
    diagnostics behavior."""

    @abstractmethod
    async def fetch_line_diagnostics(
        self, *, account: str | None, did: str | None
    ) -> LineDiagnostics: ...

    @abstractmethod
    async def close(self) -> None: ...


class RemediationRepository(ABC):
    """Reads and repairs a sub-account's registration settings on the provider.
    Provider-scoped and owns its client."""

    @abstractmethod
    async def get_max_expiry(self, sub_account: str) -> str:
        """Return the sub-account's current registration ``max_expiry`` (seconds).
        Raises ``ValueError`` if the sub-account is unknown; ``ProviderLookupError``
        on source failure."""
        ...

    @abstractmethod
    async def ensure_max_expiry(
        self, sub_account: str, target: str
    ) -> MaxExpiryOutcome:
        """Idempotently drive ``max_expiry`` to ``target``: read config; if already
        at ``target`` do no write; otherwise set and read-back verify. Raises
        ``ValueError`` if unknown; ``ProviderLookupError`` on source failure."""
        ...

    @abstractmethod
    async def close(self) -> None: ...


class CallPolicyRepository(ABC):
    """What a household wants its line to do with incoming calls (WS8b §3).

    Obtained from ``BoundProvider.call_policy()``, which owns the client (so
    there is no ``close``). Provider-neutral: the service states the policy it
    wants and the handles it holds; the adapter decides the provider calls.

    An adapter that holds the rules at the provider (``stores_rules``) returns
    its handles; one that decides each call as it arrives returns ``""`` for
    every key and must set the provider's fallback, for when its decision
    endpoint is unreachable, to **ring the line**.

    Failure contract: once its first provider write has been sent, ``apply``
    and ``reconcile`` raise only ``PolicyApplyError`` (§4.1).
    """

    @abstractmethod
    async def attach_line(
        self,
        number: str,
        *,
        requested_voicemail: str | None,
        recorded_voicemail: str | None,
    ) -> LineAttachment:
        """Find the number's line and the voicemail box to use (creating one
        if the household has none). Raises ``UnknownVoicemailError``,
        ``MultipleVoicemailsError``, or ``ValueError`` for an unknown line."""
        ...

    @abstractmethod
    async def apply(
        self, desired: CallPolicy, current: PolicyHandles, change: PolicyChange
    ) -> PolicyHandles:
        """Make the provider hold ``desired`` for the aspects and contacts in
        ``change``; nothing else. Returns the full new handles."""
        ...

    @abstractmethod
    async def reconcile(
        self, desired: CallPolicy, current: PolicyHandles
    ) -> PolicyHandles:
        """Bring the whole line to ``desired`` (enable, disable, recovery)."""
        ...


# Opaque provider sub-account config the parental-controls service shuttles
# between resolve/lock commands without inspecting its fields.
SubAccountConfig = dict[str, str]


class ParentalControlsProviderRepository(ABC):
    """Provider-side provisioning for parental controls: DID routing,
    CallerID filtering, sub-account lock-international, and
    voicemail. Provider-scoped and owns its client.

    Distinct from the DB-backed ``ParentalControlsRepository`` (which persists
    controls/contacts/schedules): this ABC only talks to the provider. Commands
    raise ``ProviderLookupError`` on provider failure; ``resolve_sub_account``
    raises ``ValueError`` when the DID/sub-account can't be found."""

    @abstractmethod
    async def resolve_sub_account(self, did: str) -> tuple[str, SubAccountConfig]:
        """Resolve the DID to its sub-account username + config (fast path via
        ``account:`` routing, else fallback match by callerid_number)."""
        ...

    @abstractmethod
    async def get_sub_account_config(self, account: str) -> SubAccountConfig: ...

    @abstractmethod
    async def apply_did_routing(self, did: str, routing: str) -> None: ...

    @abstractmethod
    async def set_lock_international(
        self, config: SubAccountConfig, lock: bool
    ) -> None:
        """Full-replace the sub-account with lock_international overridden."""
        ...

    @abstractmethod
    async def list_voicemails(self) -> list[VoicemailOption]: ...

    @abstractmethod
    async def create_voicemail(self, digits: str, name: str, password: str) -> str:
        """Create a voicemail box, preferring mailbox number ``digits``.

        Returns the mailbox number actually created: mailbox numbers can be a
        namespace shared with other households (WS6), so the provider may
        allocate another one when ``digits`` is taken."""
        ...

    @abstractmethod
    async def set_caller_id_filter(
        self, *, callerid: str, did: str, routing: str, note: str
    ) -> str:
        """Create a CallerID filter; returns the new filtering id."""
        ...

    @abstractmethod
    async def route_caller_id_filter(
        self, *, filtering_id: str, callerid: str, did: str, routing: str, note: str
    ) -> str:
        """Point an existing CallerID filter somewhere else, in place, so the
        caller is never without a filter. Returns the filter's id: the same
        one, or a new one if the provider no longer had it."""
        ...

    @abstractmethod
    async def delete_caller_id_filter(self, filtering_id: str) -> None: ...

    @abstractmethod
    async def close(self) -> None: ...


class WizardProviderRepository(ABC):
    """Provider-side provisioning for the setup wizard: credential validation,
    DID/location/rate-center/server catalogs, sub-account create/configure, DID
    ordering, E911, and registration status. Provider-scoped and owns its client.

    Commands raise ``ProviderLookupError`` on generic provider failure; a few
    surface specific domain errors (``DIDNotAvailableError``,
    ``SubAccountUsernameTakenError``) so the service can react."""

    @abstractmethod
    async def validate_credentials(self) -> tuple[str, str]:
        """Validate the client's credentials; return (current_balance, server_ip)."""
        ...

    @abstractmethod
    async def get_balance(self) -> str: ...

    @abstractmethod
    async def list_locations(self, country: str) -> list[LocationOption]: ...

    @abstractmethod
    async def list_rate_centers(
        self, country: str, location: str
    ) -> list[RateCenterOption]: ...

    @abstractmethod
    async def list_available_numbers(
        self, country: str, location: str, rate_center: str
    ) -> list[AvailableNumber]: ...

    @abstractmethod
    async def list_servers(self) -> list[ServerOption]: ...

    @abstractmethod
    async def get_registration_status(
        self, sub_account: str
    ) -> RegistrationStatusResponse: ...

    @abstractmethod
    async def list_e911_address_types(self) -> list[E911AddressType]: ...

    @abstractmethod
    async def fetch_e911_address(self, did: str) -> E911Address | None:
        """The 911 address on file for ``did``.

        ``None`` only when the provider says outright that the number has no
        911 service. An answer that does not settle it (a failure, or a
        success carrying no address) raises ``ProviderLookupError``."""
        ...

    @abstractmethod
    async def order_did(
        self,
        *,
        did: str,
        routing: str,
        pop: str,
        dialtime: int,
        cnam: int,
        billing_type: int,
    ) -> DIDOrderResult:
        """Order a DID. Raises ``DIDNotAvailableError`` if unavailable.

        Never re-sent automatically (a second order spends money). When the
        provider's answer is lost, the purchase is confirmed by reading
        provider state (``DIDOrderResult.read_back``); if that does not show
        the number, or the read fails, raises
        ``ProviderWriteUnconfirmedError``."""
        ...

    @abstractmethod
    async def find_did(self, did: str) -> ProvisionedDID | None:
        """Read whether ``did`` is on the provider account (``None`` if not).
        Raises ``ProviderWriteUnconfirmedError`` when the read fails — used to
        resolve a previously unconfirmed order before ordering again."""
        ...

    @abstractmethod
    async def create_sub_account(self, **params: str) -> SubAccountCreateResult:
        """Create a sub-account. Raises ``SubAccountUsernameTakenError`` if the
        username is taken (the service retries with a new name). An
        indeterminate create is resolved by reading provider state (adopting
        the existing sub-account), retried once if absent, then raises
        ``ProviderWriteUnconfirmedError``."""
        ...

    @abstractmethod
    async def find_sub_account(
        self, *, username: str, password: str
    ) -> SubAccountCreateResult | None:
        """The sub-account with this username **and** password (``None`` if
        there is none). The password, made up for one create, is what proves
        it came from that create: a name alone could be another line's."""
        ...

    @abstractmethod
    async def sub_account_has(self, **params: str) -> bool:
        """Whether the sub-account named by ``id`` reports every one of these
        settings. Changes nothing."""
        ...

    @abstractmethod
    async def configure_sub_account(self, **params: str) -> None:
        """Replace a sub-account's settings. An indeterminate outcome is
        resolved by reading them back, and repeated once if they did not
        take."""
        ...

    @abstractmethod
    async def validate_e911(self, *, did: str, **addr: str) -> None:
        """Ask the provider whether the address can be a 911 location.

        Raises ``E911AddressRejectedError`` only when the provider examined
        the address and refused it. Every other failure (the provider did
        not answer, answered with an error about something else, or could
        not be reached) is a ``ProviderLookupError`` or a credential error."""
        ...

    @abstractmethod
    async def provision_e911(self, *, did: str, **addr: str) -> None:
        """Start 911 service for a number at the address.

        Raises ``E911WriteUnconfirmedError`` when the request was sent and
        its outcome is unknown; any other error means it was not applied."""
        ...

    @abstractmethod
    async def update_e911(self, *, did: str, **addr: str) -> None:
        """Replace the 911 address of a number that already has one.

        Raises ``E911WriteUnconfirmedError`` when the request was sent and
        its outcome is unknown; any other error means it was not applied."""
        ...

    @abstractmethod
    async def delete_sub_account(self, sub_account_id: str) -> None: ...

    @abstractmethod
    async def close(self) -> None: ...

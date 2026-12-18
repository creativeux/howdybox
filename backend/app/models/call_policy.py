"""The call policy: what HowdyBox wants a line to do with each call (WS8b §2.1).

Frozen domain values, not API models. The service builds them from the
household's rows and keeps them in memory; a policy is never stored whole.
Provider adapters translate a policy into their own mechanism, and a
provider that decides each call as it arrives asks ``app.call_decision``.

Provisional: like the provider contracts, these types are internal until a
second adapter exists (WS8b Path B).
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import time
from enum import StrEnum

from app.models.parental_controls import AfterHoursAction, ScheduleType


@dataclass(frozen=True)
class PolicyContact:
    contact_id: uuid.UUID
    # Bare digits exactly as stored (``normalize_phone_number``); may carry a
    # leading country digit. Not E.164.
    number: str
    label: str
    emergency: bool


@dataclass(frozen=True)
class PolicyWindow:
    kind: ScheduleType  # WEEKDAY starts Mon-Fri, WEEKEND starts Sat-Sun
    start: time  # the line's local wall clock
    # ``end <= start`` is overnight: it ends the next morning. The API refuses
    # ``start == end`` (422), so an equal pair never reaches a policy.
    end: time


@dataclass(frozen=True)
class CallPolicy:
    number: str  # the line's DID, bare digits
    line_ref: str  # opaque line handle
    voicemail_ref: str  # opaque mailbox handle
    timezone: str  # IANA zone of the phone's location
    enabled: bool
    allow_all_callers: bool
    after_hours: AfterHoursAction
    lock_international: bool
    contacts: tuple[PolicyContact, ...]  # database order (created_at)
    windows: tuple[PolicyWindow, ...]  # 0-2, distinct kinds


# --- The contract's values (WS8b §2.2, §2.4, §3.1) --------------------------


@dataclass(frozen=True)
class PolicyHandles:
    """The provider's handles for a line's rules: opaque strings the adapter
    owns (VoIP.ms: filter and time-condition ids). ``""`` means none.

    ``current`` holds a key for every contact and window row that exists;
    contacts and windows an operation adds appear in ``desired`` only.
    """

    contacts: Mapping[uuid.UUID, str] = field(default_factory=dict)
    windows: Mapping[ScheduleType, str] = field(default_factory=dict)


@dataclass(frozen=True)
class LineAttachment:
    line_ref: str
    voicemail_ref: str


class PolicyAspect(StrEnum):
    ADMISSION = "admission"  # allow-all-callers
    HOURS = "hours"  # windows, timezone, after-hours action
    INTERNATIONAL = "international"  # international dialling lock


@dataclass(frozen=True)
class PolicyChange:
    """What an ``apply`` must make the provider hold: these aspects and these
    contacts (added, changed or removed)."""

    aspects: frozenset[PolicyAspect] = frozenset()
    contacts: frozenset[uuid.UUID] = frozenset()


class PolicyApplyError(Exception):
    """``apply`` or ``reconcile`` failed after its first provider write.

    ``handles`` is the full authoritative set for the keys of ``current``
    (never a delta); ``orphans`` are refs that may exist with no row to hold
    them; ``cause`` is the original exception, which the service re-raises.
    """

    def __init__(
        self,
        handles: PolicyHandles,
        orphans: tuple[str, ...],
        cause: Exception,
    ) -> None:
        self.handles = handles
        self.orphans = orphans
        self.cause = cause
        super().__init__(f"call policy write failed: {type(cause).__name__}")

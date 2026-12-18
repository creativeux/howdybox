"""The call policy: what HowdyBox wants a line to do with each call (WS8b §2.1).

Frozen domain values, not API models. The service builds them from the
household's rows and keeps them in memory; a policy is never stored whole.
Provider adapters translate a policy into their own mechanism, and a
provider that decides each call as it arrives asks ``app.call_decision``.

Provisional: like the provider contracts, these types are internal until a
second adapter exists (WS8b Path B).
"""

import uuid
from dataclasses import dataclass
from datetime import time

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

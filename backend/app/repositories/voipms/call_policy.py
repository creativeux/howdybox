"""The call policy on VoIP.ms (WS8b §3.6): caller-ID filters, time conditions,
the number's routing and the line's international lock.

``plan`` is pure and is the only place a VoIP.ms routing string is built.
``VoipMsCallPolicyRepository`` sends the calls, in the order the service sent them
before WS8b, through the commands in ``VoipMsPolicyCommands``
(which keep the WS7 confirmation, retry and ``used_filter`` reuse).

Deliberate differences from before (spec §8.4): a schedule save creates each
condition once and makes no call while off (D4); a failure reports the
handles that exist now (D6); disable stores ``""`` for the conditions it
deleted (D8); a filter delete that fails definitely is followed by a read,
and an absent filter counts as deleted (D16); a contact change on a line
whose entry condition is unknown rebuilds the hours (D18).
"""

import logging
import secrets
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import time

from app.clients.voipms import VoipMsError, VoipMsIndeterminateError
from app.models.call_policy import (
    CallPolicy,
    LineAttachment,
    PolicyApplyError,
    PolicyAspect,
    PolicyChange,
    PolicyContact,
    PolicyHandles,
)
from app.models.parental_controls import (
    SCHEDULE_DAYS,
    AfterHoursAction,
    MultipleVoicemailsError,
    ScheduleType,
    UnknownVoicemailError,
)
from app.repositories.protocols import (
    CallPolicyRepository,
    ProviderLookupError,
    ProviderWriteUnconfirmedError,
    SubAccountConfig,
)
from app.repositories.voipms.policy_commands import (
    VoipMsPolicyCommands,
)
from app.repositories.voipms.reference_clock import WeeklyRange, to_reference_ranges
from app.repositories.voipms.scope import VoipMsAccess

logger = logging.getLogger(__name__)

# VoIP.ms truncates time-condition names to 15 characters, so the weekday /
# weekend discriminator must appear within the first 15 chars (placing it at
# the end collides: "HB_<did>_weekday" and "_weekend" both truncate equal).
_TC_NAME_MAX_LEN = 15

# Weekend first: with both windows the weekday condition's no-match leads to
# the weekend one, so the weekend id must exist first.
_BUILD_ORDER = (ScheduleType.WEEKEND, ScheduleType.WEEKDAY)

# A box made for a household that has none.
_FIRST_MAILBOX = "101"
_MAILBOX_NAME = "HowdyBox Voicemail"


def _tc_name(did: str, schedule_type: ScheduleType) -> str:
    """A VoIP.ms time-condition name unique within 15 characters."""
    disc = "wd" if schedule_type == ScheduleType.WEEKDAY else "we"
    return f"HB{disc}_{did}"[:_TC_NAME_MAX_LEN]


def _tc_ranges(
    start: time, end: time, schedule_type: ScheduleType, tz_name: str
) -> list[WeeklyRange]:
    """The reference-clock ranges of one window's time condition.

    A line-local window on the window's days, converted to the VoIP.ms clock.
    An overnight window (end <= start), or one that crosses midnight only once
    converted, comes back as an evening range on the window's days plus a
    morning range on the day after each (weekdays: Mon-Fri evening, Tue-Sat
    morning; weekend: Sat-Sun evening, Sun and Mon morning), all in the
    window's own condition. The chain rings when either condition matches, so
    a morning tail on the other kind's day still rings; and the night belongs
    to the day it started on, as ``app.call_decision`` reads it.

    Raises ``EmptyWindowError`` (a ``ValueError``) if start equals end.
    """
    first_day, last_day = SCHEDULE_DAYS[schedule_type]
    return to_reference_ranges(start, end, first_day, last_day, tz_name)


# --- the plan (pure) -------------------------------------------------------------


@dataclass(frozen=True)
class TimeConditionPlan:
    name: str
    routing_match: str
    routing_nomatch: str
    ranges: tuple[WeeklyRange, ...]


@dataclass(frozen=True)
class VoipMsPlan:
    number_routing: str
    time_conditions: dict[ScheduleType, TimeConditionPlan]
    contact_routing: dict[uuid.UUID, str]


def _entry_kind(policy: CallPolicy) -> ScheduleType | None:
    """The window the chain starts at: weekday with both, else the only one."""
    kinds = {w.kind for w in policy.windows}
    if ScheduleType.WEEKDAY in kinds:
        return ScheduleType.WEEKDAY
    return next(iter(kinds), None)


def plan(policy: CallPolicy, window_refs: dict[ScheduleType, str]) -> VoipMsPlan:
    """The routing that realises ``policy``, given each window's TC id (the
    stored handles, or the ids just created in a rebuild).

    - The held target is ``sys:busy`` for BUSY, else the box.
    - The number: off → the line; on and allow-all off → held; on and
      allow-all on → the entry TC, or the line with no windows. An empty
      entry ref is treated as no windows.
    - Each window's TC matches → the line. With one window its no-match is
      held; with two the weekend's is held and the weekday's leads to the
      weekend TC.
    - A contact: emergency, or controls off → the line; otherwise the entry
      TC when its ref is known, else the line.

    Raises ``EmptyWindowError`` for a window with ``start == end``.
    """
    line = f"account:{policy.line_ref}"
    if policy.after_hours == AfterHoursAction.BUSY:
        held = "sys:busy"
    else:
        held = f"vm:{policy.voicemail_ref}"
    entry = _entry_kind(policy)
    entry_ref = window_refs.get(entry, "") if entry is not None else ""
    open_routing = f"tc:{entry_ref}" if entry_ref else line

    if not policy.enabled:
        number = line
    elif policy.allow_all_callers:
        number = open_routing
    else:
        number = held

    both = len({w.kind for w in policy.windows}) == 2
    conditions = {}
    for w in policy.windows:
        if both and w.kind == ScheduleType.WEEKDAY:
            nomatch = f"tc:{window_refs.get(ScheduleType.WEEKEND, '')}"
        else:
            nomatch = held
        conditions[w.kind] = TimeConditionPlan(
            name=_tc_name(policy.number, w.kind),
            routing_match=line,
            routing_nomatch=nomatch,
            ranges=tuple(_tc_ranges(w.start, w.end, w.kind, policy.timezone)),
        )

    contacts = {
        c.contact_id: (line if c.emergency or not policy.enabled else open_routing)
        for c in policy.contacts
    }
    return VoipMsPlan(number, conditions, contacts)


# --- the adapter ---------------------------------------------------------------------


@dataclass
class _Run:
    """One apply or reconcile: the handles as they stand, and what it made."""

    current: PolicyHandles
    contacts: dict[uuid.UUID, str] = field(default_factory=dict)
    windows: dict[ScheduleType, str] = field(default_factory=dict)
    wrote: bool = False
    # Refs made for keys ``current`` does not hold (compensated on failure).
    made: list[tuple[str, str]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.contacts = dict(self.current.contacts)
        self.windows = dict(self.current.windows)

    def handles(self) -> PolicyHandles:
        return PolicyHandles(dict(self.contacts), dict(self.windows))

    def authoritative(self) -> PolicyHandles:
        """Only the keys of ``current``, each as it exists now."""
        return PolicyHandles(
            {k: v for k, v in self.contacts.items() if k in self.current.contacts},
            {k: v for k, v in self.windows.items() if k in self.current.windows},
        )


class VoipMsCallPolicyRepository(CallPolicyRepository):
    """``CallPolicyRepository`` on VoIP.ms. One per request (it keeps the line
    config ``attach_line`` read, so enable sends no second
    ``getSubAccounts``)."""

    def __init__(self, access: VoipMsAccess) -> None:
        self._commands = VoipMsPolicyCommands(access, owns_client=False)
        self._line_config: tuple[str, SubAccountConfig] | None = None

    # --- attach_line ---------------------------------------------------------

    async def attach_line(
        self,
        number: str,
        *,
        requested_voicemail: str | None,
        recorded_voicemail: str | None,
    ) -> LineAttachment:
        line, config = await self._commands.resolve_sub_account(number)
        self._line_config = (line, config)

        if requested_voicemail is not None:
            boxes = await self._commands.list_voicemails()
            # A requested box must be one of the household's own (the listing
            # is scoped to them under shared tenancy). One error for "not
            # ours" and "does not exist" (no oracle).
            if requested_voicemail not in {b.mailbox for b in boxes}:
                raise UnknownVoicemailError()
            return LineAttachment(line, requested_voicemail)
        if recorded_voicemail:
            return LineAttachment(line, recorded_voicemail)

        boxes = await self._commands.list_voicemails()
        if not boxes:
            # The provider may allocate another number when 101 is taken
            # (shared mailbox namespace, WS6): record the one it created.
            box = await self._commands.create_voicemail(
                digits=_FIRST_MAILBOX,
                name=_MAILBOX_NAME,
                password=secrets.token_hex(4)[:8],
            )
            return LineAttachment(line, box)
        if len(boxes) == 1:
            return LineAttachment(line, boxes[0].mailbox)
        raise MultipleVoicemailsError(list(boxes))

    # --- apply and reconcile ---------------------------------------------------

    async def apply(
        self, desired: CallPolicy, current: PolicyHandles, change: PolicyChange
    ) -> PolicyHandles:
        run = _Run(current)
        try:
            await self._apply(run, desired, change)
        except Exception as exc:
            err = await self._failed(run, exc)
            if err is exc:
                raise
            raise err from exc
        return run.handles()

    async def reconcile(
        self, desired: CallPolicy, current: PolicyHandles
    ) -> PolicyHandles:
        run = _Run(current)
        try:
            if desired.enabled:
                await self._hours(run, desired)
                await self._international(run, desired)
                # A contact the routing left without a filter.
                line = f"account:{desired.line_ref}"
                for c in self._existing(run, desired):
                    if not run.contacts.get(c.contact_id):
                        await self._create_filter(run, desired, c, line)
            else:
                await self._off(run, desired)
        except Exception as exc:
            err = await self._failed(run, exc)
            if err is exc:
                raise
            raise err from exc
        return run.handles()

    async def _apply(
        self, run: _Run, desired: CallPolicy, change: PolicyChange
    ) -> None:
        aspects = set(change.aspects)
        if (
            (PolicyAspect.ADMISSION in aspects or change.contacts)
            and desired.enabled
            and desired.windows
            and not self._entry_ref(desired, run.windows)
        ):
            # Hours are set but their entry condition is not known (an
            # earlier push did not finish): never route around the hours;
            # rebuild them, which routes the number and the contacts as well
            # (§3.3 self-heal; contact changes since D18).
            aspects.add(PolicyAspect.HOURS)

        routed: set[uuid.UUID] = set()
        if PolicyAspect.HOURS in aspects:
            routed = await self._hours(run, desired)
        elif PolicyAspect.ADMISSION in aspects:
            number = plan(desired, run.windows).number_routing
            await self._route_number(run, desired.number, number)
        if PolicyAspect.INTERNATIONAL in aspects:
            await self._international(run, desired)

        if not change.contacts:
            return
        wanted = {c.contact_id: c for c in desired.contacts}
        routing = plan(desired, run.windows).contact_routing
        for contact_id in self._in_db_order(change.contacts, desired):
            if contact_id in routed:
                continue
            contact = wanted.get(contact_id)
            if contact is None:
                await self._delete_filter(run, desired.number, contact_id)
            elif run.contacts.get(contact_id):
                await self._route_filter(run, desired, contact, routing[contact_id])
            else:
                await self._create_filter(run, desired, contact, routing[contact_id])

    # --- the aspects -------------------------------------------------------------

    async def _hours(self, run: _Run, desired: CallPolicy) -> set[uuid.UUID]:
        """The HOURS sequence; returns the contacts it routed."""
        if not desired.enabled:
            # Off: only drop the conditions of kinds no longer wanted (D4: no
            # condition is made for a line that is off).
            await self._delete_windows(run, self._unwanted(run, desired))
            return set()

        plan(desired, {})  # every window converts, before any call
        refs: dict[ScheduleType, str] = {}
        kinds = {w.kind for w in desired.windows}
        for kind in _BUILD_ORDER:
            if kind not in kinds:
                continue
            old = run.windows.get(kind, "")
            if old:
                await self._delete_tc(run, kind, old)
            spec = plan(desired, refs).time_conditions[kind]
            run.wrote = True
            new = await self._commands.create_time_condition(
                name=spec.name,
                routing_match=spec.routing_match,
                routing_nomatch=spec.routing_nomatch,
                ranges=spec.ranges,
            )
            refs[kind] = new
            run.windows[kind] = new
            if kind not in run.current.windows:
                run.made.append(("tc", new))

        final = plan(desired, refs)
        await self._route_number(run, desired.number, final.number_routing)
        routed = set()
        for c in self._existing(run, desired):
            await self._route_filter(
                run, desired, c, final.contact_routing[c.contact_id]
            )
            routed.add(c.contact_id)
        await self._delete_windows(run, self._unwanted(run, desired))
        return routed

    async def _off(self, run: _Run, desired: CallPolicy) -> None:
        """Controls off: everything rings. No international call."""
        line = f"account:{desired.line_ref}"
        await self._route_number(run, desired.number, line)
        if any(run.windows.values()):
            # Contacts' filters lead to the conditions: point them at the
            # phone before those are deleted.
            for c in self._existing(run, desired):
                await self._route_filter(run, desired, c, line)
        # D8: the deleted conditions' refs are not kept.
        await self._delete_windows(run, list(run.windows))

    async def _international(self, run: _Run, desired: CallPolicy) -> None:
        # §3.2: after ``attach_line`` (enable), the config it read is the
        # line's, and is what v0 locked, so no second ``getSubAccounts``.
        if self._line_config is not None:
            config = self._line_config[1]
        else:
            config = await self._commands.get_sub_account_config(desired.line_ref)
        run.wrote = True
        await self._commands.set_lock_international(config, desired.lock_international)

    # --- single objects ----------------------------------------------------------

    async def _route_number(self, run: _Run, number: str, routing: str) -> None:
        run.wrote = True
        await self._commands.apply_did_routing(number, routing)

    async def _route_filter(
        self, run: _Run, desired: CallPolicy, c: PolicyContact, routing: str
    ) -> None:
        ref = run.contacts.get(c.contact_id, "")
        if not ref:
            await self._create_filter(run, desired, c, routing)
            return
        run.wrote = True
        # In place; a filter the provider no longer has is made again.
        run.contacts[c.contact_id] = await self._commands.route_caller_id_filter(
            filtering_id=ref,
            callerid=c.number,
            did=desired.number,
            routing=routing,
            note=c.label,
        )

    async def _create_filter(
        self, run: _Run, desired: CallPolicy, c: PolicyContact, routing: str
    ) -> None:
        run.wrote = True
        new = await self._commands.set_caller_id_filter(
            callerid=c.number, did=desired.number, routing=routing, note=c.label
        )
        run.contacts[c.contact_id] = new
        if c.contact_id not in run.current.contacts:
            run.made.append(("filter", new))

    async def _delete_filter(
        self, run: _Run, number: str, contact_id: uuid.UUID
    ) -> None:
        ref = run.contacts.get(contact_id, "")
        if not ref:
            return
        run.wrote = True
        try:
            await self._commands.delete_caller_id_filter(ref)
        except Exception as exc:
            if not await self._filter_gone(exc, number, ref):
                raise
        run.contacts[contact_id] = ""

    async def _filter_gone(self, exc: Exception, number: str, ref: str) -> bool:
        """D16: after a definite delete failure, whether the filter is absent.

        An outcome still unknown after the WS7 retry keeps the old ref.
        """
        if _indeterminate(exc):
            return False
        try:
            remaining = await self._commands.filter_ids(number)
        except (ProviderLookupError, VoipMsError):
            logger.warning(
                "Could not read the CallerID filters after a failed delete",
                exc_info=True,
            )
            return False
        return ref not in remaining

    async def _delete_tc(self, run: _Run, kind: ScheduleType, ref: str) -> None:
        run.wrote = True
        # The client treats an already-deleted condition as deleted.
        await self._commands.delete_time_condition(ref)
        run.windows[kind] = ""

    async def _delete_windows(self, run: _Run, kinds: Iterable[ScheduleType]) -> None:
        for kind in list(kinds):
            ref = run.windows.get(kind, "")
            if ref:
                await self._delete_tc(run, kind, ref)
            run.windows[kind] = ""

    # --- failure -------------------------------------------------------------------

    async def _failed(self, run: _Run, exc: Exception) -> Exception:
        """The exception to raise: ``exc`` itself before the first write,
        otherwise a ``PolicyApplyError`` with the authoritative handles."""
        if not run.wrote:
            return exc
        orphans: list[str] = []
        for kind, ref in run.made:
            try:
                if kind == "tc":
                    await self._commands.delete_time_condition(ref)
                else:
                    await self._commands.delete_caller_id_filter(ref)
            except Exception:
                orphans.append(ref)
        return PolicyApplyError(run.authoritative(), tuple(orphans), exc)

    # --- helpers ---------------------------------------------------------------------

    @staticmethod
    def _existing(run: _Run, desired: CallPolicy) -> list[PolicyContact]:
        """Desired contacts that have a row (a key in ``current``)."""
        return [c for c in desired.contacts if c.contact_id in run.current.contacts]

    @staticmethod
    def _unwanted(run: _Run, desired: CallPolicy) -> list[ScheduleType]:
        kinds = {w.kind for w in desired.windows}
        return [k for k in run.windows if k not in kinds]

    @staticmethod
    def _entry_ref(desired: CallPolicy, windows: dict[ScheduleType, str]) -> str:
        entry = _entry_kind(desired)
        return windows.get(entry, "") if entry is not None else ""

    @staticmethod
    def _in_db_order(ids: frozenset[uuid.UUID], desired: CallPolicy) -> list[uuid.UUID]:
        order = [c.contact_id for c in desired.contacts]
        known = [i for i in order if i in ids]
        removed = sorted((i for i in ids if i not in order), key=str)
        return known + removed


def _indeterminate(exc: BaseException) -> bool:
    """Whether ``exc`` (or what it wraps) is an unknown outcome."""
    visited: set[int] = set()
    seen: BaseException | None = exc
    while seen is not None and id(seen) not in visited:
        if isinstance(seen, VoipMsIndeterminateError | ProviderWriteUnconfirmedError):
            return True
        visited.add(id(seen))
        seen = seen.__cause__
    return False

"""VoIP.ms diagnostic snapshot — the documented exemption from the translator ABC.

Unlike the provider-scoped translators here, the snapshot deliberately captures
VoIP.ms's *verbatim* API state (it consumes the raw ``VoipMs*Response`` shapes) so
diagnostics can inspect the actual provider config. It is therefore intentionally
VoIP.ms-specific and does NOT implement a provider-agnostic ABC. It lives under
``repositories/voipms/`` for that reason, flagged here so it isn't mistaken for a
normal translator.
"""

import logging
from dataclasses import replace
from datetime import time
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx
from pydantic import ValidationError

from app.clients.voipms import (
    IndeterminateReason,
    VoipMsError,
    VoipMsIndeterminateError,
    is_provider_timeout,
)
from app.models.call_policy import CallPolicy
from app.models.parental_controls import SCHEDULE_DAYS, ScheduleType
from app.models.snapshot import AnomalyFlag, AnomalySeverity, SnapshotData
from app.repositories.voipms.call_policy import plan
from app.repositories.voipms.models.cdr import VoipMsCDRResponse
from app.repositories.voipms.models.diagnostics import (
    VoipMsBalanceAdvancedResponse,
    VoipMsCallerIDFilteringResponse,
    VoipMsCallHuntingsResponse,
    VoipMsDIDsInfoResponse,
    VoipMsDISAsResponse,
    VoipMsForwardingsResponse,
    VoipMsIVRsResponse,
    VoipMsQueuesResponse,
    VoipMsRegistrationStatusResponse,
    VoipMsRingGroupsResponse,
    VoipMsServersInfoResponse,
    VoipMsSIPURIsResponse,
    VoipMsSubAccountsResponse,
    VoipMsTimeConditionsResponse,
    VoipMsVoicemailsResponse,
)
from app.repositories.voipms.reference_clock import (
    VOIPMS_REFERENCE_TZ,
    to_reference_ranges,
)
from app.repositories.voipms.time_conditions import (
    HOUR_FIELDS,
    describe_hours,
    encode_ranges,
    same_hours,
)
from app.schedule_timezone import EmptyWindowError

logger = logging.getLogger(__name__)


def _expected_hours(sched: dict[str, Any], tz_name: str) -> dict[str, str] | None:
    """The hour fields the push path writes for a DB schedule row.

    Built exactly as the push path builds them (line-local window converted to
    the VoIP.ms reference clock, split into evening and morning ranges when it
    crosses midnight there) so the mismatch check compares like with like.
    Malformed stored data returns ``None`` rather than raising, so a
    diagnostic never fails on it.
    """
    try:
        start = time.fromisoformat(sched.get("active_start", ""))
        end = time.fromisoformat(sched.get("active_end", ""))
        first_day, last_day = SCHEDULE_DAYS[ScheduleType(sched.get("schedule_type"))]
        ranges = to_reference_ranges(start, end, first_day, last_day, tz_name)
    except (ValueError, TypeError, KeyError):
        return None
    return encode_ranges(ranges)


# --- Anomaly check functions ---
# Each: (raw_data: dict) -> AnomalyFlag | None


def _check_not_registered(data: dict[str, Any]) -> AnomalyFlag | None:
    reg = data.get("registration")
    if reg and reg.get("registered") != "yes":
        return AnomalyFlag(
            id="not_registered",
            section="Registration",
            severity=AnomalySeverity.CRITICAL,
            title="Not Registered",
            detail=(
                "The phone is not currently registered with VoIP.ms. "
                "It cannot receive or make calls."
            ),
        )
    return None


def _check_pop_mismatch(data: dict[str, Any]) -> AnomalyFlag | None:
    did_config = data.get("did_config")
    registrations = data.get("registrations", [])
    if did_config and registrations:
        did_pop = did_config.get("pop", "")
        reg_pop = registrations[0].get("server_pop", "")
        if did_pop and reg_pop and did_pop != reg_pop:
            return AnomalyFlag(
                id="pop_mismatch",
                section="Registration",
                severity=AnomalySeverity.WARNING,
                title="POP Mismatch",
                detail=(
                    f"DID is on POP {did_pop} but phone registered on "
                    f"POP {reg_pop}. This may cause routing issues."
                ),
            )
    return None


def _check_low_balance(data: dict[str, Any]) -> AnomalyFlag | None:
    balance_data = data.get("balance")
    if not balance_data:
        return None
    try:
        balance = Decimal(balance_data.get("current_balance", ""))
    except (InvalidOperation, TypeError):
        raw_value = balance_data.get("current_balance", "")
        logger.warning("Could not parse balance value %r", raw_value)
        return AnomalyFlag(
            id="balance_parse_error",
            section="Account Health",
            severity=AnomalySeverity.INFO,
            title="Balance Unreadable",
            detail=f"Could not parse balance value: {raw_value!r}",
        )
    if balance <= 0:
        return AnomalyFlag(
            id="zero_balance",
            section="Account Health",
            severity=AnomalySeverity.CRITICAL,
            title="Zero/Negative Balance",
            detail=(f"Account balance is ${balance:.2f}. Calls may be suspended."),
        )
    if balance <= 1:
        return AnomalyFlag(
            id="low_balance",
            section="Account Health",
            severity=AnomalySeverity.WARNING,
            title="Low Balance",
            detail=(f"Account balance is ${balance:.2f}. Consider adding funds."),
        )
    return None


def _check_missing_failovers(data: dict[str, Any]) -> AnomalyFlag | None:
    did_config = data.get("did_config")
    if did_config:
        missing = []
        if not did_config.get("failover_busy"):
            missing.append("busy")
        if not did_config.get("failover_unreachable"):
            missing.append("unreachable")
        if not did_config.get("failover_noanswer"):
            missing.append("no answer")
        if missing:
            return AnomalyFlag(
                id="missing_failovers",
                section="DID Configuration",
                severity=AnomalySeverity.WARNING,
                title="Missing Failovers",
                detail=(
                    f"No failover configured for: {', '.join(missing)}. "
                    "Callers may get dead air if the phone is unavailable."
                ),
            )
    return None


def _check_routing_to_system(data: dict[str, Any]) -> AnomalyFlag | None:
    did_config = data.get("did_config")
    if did_config:
        routing = did_config.get("routing", "")
        bad_routes = {
            "sys:busy",
            "sys:hangup",
            "sys:noservice",
            "sys:disconnected",
        }
        if routing in bad_routes:
            return AnomalyFlag(
                id="routing_to_system",
                section="DID Configuration",
                severity=AnomalySeverity.CRITICAL,
                title="DID Routing to System Action",
                detail=(
                    f"DID is routing to '{routing}'. All incoming calls "
                    "will hear a busy/disconnect tone."
                ),
            )
    return None


def _check_high_inbound_failure_rate(
    data: dict[str, Any],
) -> AnomalyFlag | None:
    inbound = data.get("cdr_inbound", [])
    if len(inbound) < 3:
        return None
    answered = sum(1 for c in inbound if c.get("disposition") == "ANSWERED")
    failure_rate = 1.0 - (answered / len(inbound))
    if failure_rate > 0.5:
        return AnomalyFlag(
            id="high_inbound_failure_rate",
            section="Call Records",
            severity=AnomalySeverity.WARNING,
            title="High Inbound Failure Rate",
            detail=(
                f"{len(inbound) - answered} of {len(inbound)} inbound calls "
                f"failed ({failure_rate:.0%} failure rate) in the last 48 hours."
            ),
        )
    return None


def _check_inbound_unreachable(data: dict[str, Any]) -> AnomalyFlag | None:
    """Flag when failed inbound calls show 'Channel not available' —
    meaning VoIP.ms sent the INVITE but the ATA didn't respond."""
    inbound = data.get("cdr_inbound", [])
    if len(inbound) < 3:
        return None

    unreachable = 0
    for c in inbound:
        desc = c.get("description", "").lower()
        if c.get("disposition") != "ANSWERED" and (
            "channel not available" in desc or "failover unreachable" in desc
        ):
            unreachable += 1

    if unreachable == 0:
        return None

    pct = unreachable / len(inbound)
    if pct >= 0.25:
        return AnomalyFlag(
            id="inbound_unreachable",
            section="Call Records",
            severity=AnomalySeverity.CRITICAL,
            title="Inbound Calls Not Reaching Phone",
            detail=(
                f"{unreachable}/{len(inbound)} inbound calls "
                f"failed as 'Channel not available' in the last "
                f"48 hours. VoIP.ms is routing correctly but "
                f"cannot reach the phone — likely a NAT/firewall "
                f"issue."
            ),
        )
    return None


def _check_long_registration_interval(
    data: dict[str, Any],
) -> AnomalyFlag | None:
    """Flag when the sub-account max_expiry is too long for NAT."""
    config = data.get("sub_account_config", {})
    if not config:
        return None
    try:
        expiry = int(config.get("max_expiry", "0"))
    except (ValueError, TypeError):
        raw_value = config.get("max_expiry", "")
        logger.warning("Could not parse max_expiry value %r", raw_value)
        return AnomalyFlag(
            id="max_expiry_parse_error",
            section="Registration",
            severity=AnomalySeverity.INFO,
            title="Registration Interval Unreadable",
            detail=f"Could not parse max_expiry value: {raw_value!r}",
        )
    if expiry > 300:
        return AnomalyFlag(
            id="long_registration_interval",
            section="Registration",
            severity=AnomalySeverity.WARNING,
            title="Long Registration Interval",
            detail=(
                f"Sub-account max_expiry is {expiry}s "
                f"({expiry // 60} minutes). Behind NAT, intervals "
                f"over 5 minutes risk the NAT pinhole closing "
                f"between re-registrations, making the phone "
                f"unreachable for inbound calls."
            ),
            actionable=True,
        )
    return None


def _check_zero_duration_failures(
    data: dict[str, Any],
) -> AnomalyFlag | None:
    """Flag when all failed inbound calls have zero duration —
    the call never reached the device at all."""
    inbound = data.get("cdr_inbound", [])
    failed = [c for c in inbound if c.get("disposition") != "ANSWERED"]
    if len(failed) < 3:
        return None

    zero_dur = sum(1 for c in failed if c.get("seconds", -1) == 0)
    if zero_dur == len(failed):
        return AnomalyFlag(
            id="zero_duration_failures",
            section="Call Records",
            severity=AnomalySeverity.WARNING,
            title="All Failed Calls Are Zero-Duration",
            detail=(
                f"All {len(failed)} failed inbound calls have "
                f"0-second duration — the calls never connected "
                f"to the phone at all. This points to a network "
                f"path issue rather than a configuration problem."
            ),
        )
    return None


def _check_no_inbound_cdr(data: dict[str, Any]) -> AnomalyFlag | None:
    if len(data.get("cdr_inbound", [])) == 0:
        return AnomalyFlag(
            id="no_inbound_cdr",
            section="Call Records",
            severity=AnomalySeverity.INFO,
            title="No Inbound Calls",
            detail="No inbound calls recorded in the last 48 hours.",
        )
    return None


def _check_routing_config_drift(
    data: dict[str, Any],
    pc_context: dict[str, Any] | None = None,
) -> AnomalyFlag | None:
    """Check that the number routes where ``plan()`` says the policy needs it
    (§10): ``pc_context["policy"]`` is the household's ``CallPolicy`` and
    ``pc_context["window_refs"]`` its stored time-condition ids."""
    if not pc_context or not pc_context.get("enabled"):
        return None
    policy = pc_context.get("policy")
    if not isinstance(policy, CallPolicy) or not policy.enabled:
        return None
    did_config = data.get("did_config")
    if not did_config:
        return None

    window_refs = pc_context.get("window_refs") or {}
    try:
        expected = plan(policy, window_refs).number_routing
    except EmptyWindowError:
        # A legacy row with start == end. With the list enforced the number's
        # routing does not depend on the windows, so still check it.
        if policy.allow_all_callers:
            return None
        expected = plan(replace(policy, windows=()), {}).number_routing
    if (
        policy.allow_all_callers
        and policy.windows
        and expected == f"account:{policy.line_ref}"
    ):
        # Kept rule: with anyone allowed and hours set, an entry condition
        # whose id is not stored yet is not flagged (``plan`` would expect
        # the line there).
        return None

    actual_routing = did_config.get("routing", "")
    if actual_routing == expected:
        return None
    detail = (
        f"DID routing is '{actual_routing}' but parental controls "
        f"expects '{expected}'. Re-apply the configuration to correct it."
    )
    if (
        not policy.allow_all_callers
        and policy.windows
        and actual_routing.startswith("tc:")
    ):
        # How this app routed such a number before it enforced the list
        # during ringing hours. Re-pushing the configuration corrects it.
        detail = (
            "Only listed callers should ring this phone, but its number still "
            "leads to the ringing hours, so anyone can ring it during those "
            "hours. Re-apply the configuration to correct it."
        )
    return AnomalyFlag(
        id="routing_config_drift",
        section="Parental Controls",
        severity=AnomalySeverity.WARNING,
        title="Routing Configuration Drift",
        detail=detail,
        actionable=True,
    )


def _check_missing_filtering_rules(
    data: dict[str, Any],
    pc_context: dict[str, Any] | None = None,
) -> AnomalyFlag | None:
    """Check that all DB contacts have matching CallerIDFiltering rules."""
    if not pc_context or not pc_context.get("enabled"):
        return None
    contacts = pc_context.get("contacts", [])
    if not contacts:
        return None

    api_filters = data.get("caller_id_filters", [])
    api_filter_ids = {f.get("filtering", "") for f in api_filters}

    missing = []
    for contact in contacts:
        fid = contact.get("provider_ref", "")
        if fid and fid not in api_filter_ids:
            missing.append(contact.get("phone_number", "unknown"))

    if missing:
        return AnomalyFlag(
            id="missing_filtering_rules",
            section="Parental Controls",
            severity=AnomalySeverity.WARNING,
            title="Missing Caller ID Filtering Rules",
            detail=(
                f"{len(missing)} contact(s) have filtering rules missing from "
                f"VoIP.ms. Allowlisted callers may not be able to reach the phone."
            ),
            actionable=True,
        )
    return None


def _check_missing_time_conditions(
    data: dict[str, Any],
    pc_context: dict[str, Any] | None = None,
) -> AnomalyFlag | None:
    """Check that DB schedules reference TC IDs that exist in VoIP.ms."""
    if not pc_context or not pc_context.get("enabled"):
        return None
    schedules = pc_context.get("schedules", [])
    if not schedules:
        return None

    api_tcs = data.get("time_conditions", [])
    api_tc_ids = {t.get("timecondition", "") for t in api_tcs}

    missing = []
    for sched in schedules:
        tc_id = sched.get("provider_ref", "")
        if tc_id and tc_id not in api_tc_ids:
            missing.append(sched.get("schedule_type", "unknown"))

    if missing:
        return AnomalyFlag(
            id="missing_time_conditions",
            section="Parental Controls",
            severity=AnomalySeverity.WARNING,
            title="Missing Time Conditions",
            detail=(
                f"Schedule(s) for {', '.join(missing)} reference time condition IDs "
                f"that don't exist in VoIP.ms. Calls may fail."
            ),
            actionable=True,
        )
    return None


def _check_voicemail_missing(
    data: dict[str, Any],
    pc_context: dict[str, Any] | None = None,
) -> AnomalyFlag | None:
    """Check that the voicemail box referenced by parental controls exists."""
    if not pc_context or not pc_context.get("enabled"):
        return None
    vm_id = pc_context.get("voicemail_id", "")
    if not vm_id:
        return None

    api_vms = data.get("voicemails", [])
    vm_ids = {v.get("mailbox", "") for v in api_vms}

    if vm_id not in vm_ids:
        return AnomalyFlag(
            id="voicemail_missing",
            section="Parental Controls",
            severity=AnomalySeverity.WARNING,
            title="Voicemail Box Missing",
            detail=(
                f"Parental controls reference voicemail box {vm_id} which doesn't "
                f"exist in VoIP.ms. Calls routed to voicemail will fail."
            ),
            actionable=True,
        )
    return None


def _check_tc_schedule_mismatch(
    data: dict[str, Any],
    pc_context: dict[str, Any] | None = None,
) -> AnomalyFlag | None:
    """Check if TC hours differ from DB schedule configuration."""
    if not pc_context or not pc_context.get("enabled"):
        return None
    schedules = pc_context.get("schedules", [])
    if not schedules:
        return None

    api_tcs = data.get("time_conditions", [])
    tc_map = {t.get("timecondition", ""): t for t in api_tcs}

    # VoIP.ms enforces Time Conditions in its US-Eastern reference clock, so the
    # push path converts the line-local DB window to that clock before writing.
    # Convert the same way here, otherwise a non-Eastern line always looks
    # mismatched by its UTC offset (e.g. a Mountain line reads +2h). See CD-006.
    tz_name = pc_context.get("timezone", "") or VOIPMS_REFERENCE_TZ

    mismatches = []
    for sched in schedules:
        tc_id = sched.get("provider_ref", "")
        if not tc_id or tc_id not in tc_map:
            continue
        tc = {field: str(tc_map[tc_id].get(field, "")) for field in HOUR_FIELDS}
        expected = _expected_hours(sched, tz_name)
        if expected is None:
            # Unreadable DB row: shown verbatim, it can never match.
            db_hours = (
                f"{sched.get('active_start', '?')}-{sched.get('active_end', '?')}"
            )
        elif same_hours(tc, expected):
            continue
        else:
            db_hours = describe_hours(expected)
        mismatches.append(
            # DB values shown converted to Eastern (→ET) so they compare
            # directly with VoIP.ms; the raw DB row stores line-local hours.
            f"{sched.get('schedule_type', '?')}: "
            f"DB(→ET)={db_hours}, VoIP.ms={describe_hours(tc)}"
        )

    if mismatches:
        return AnomalyFlag(
            id="tc_schedule_mismatch",
            section="Parental Controls",
            severity=AnomalySeverity.INFO,
            title="Schedule Time Mismatch",
            detail=(
                f"Time condition hours differ from DB: {'; '.join(mismatches)}. "
                f"The time condition may have been modified outside HowdyBox."
            ),
        )
    return None


def _check_wrong_device_type(data: dict[str, Any]) -> AnomalyFlag | None:
    """Flag when sub-account device type is not set to ATA/IP Phone.

    device_type '2' = 'ATA device, IP Phone or Softphone'.
    Other values (e.g. '1' = 'Asterisk, IP PBX, Gateway or VoIP Switch')
    can prevent outbound calls from analog adapters.
    """
    config = data.get("sub_account_config", {})
    if not config:
        return None
    device_type = config.get("device_type", "")
    if device_type and device_type != "2":
        return AnomalyFlag(
            id="wrong_device_type",
            section="Sub-Account Configuration",
            severity=AnomalySeverity.WARNING,
            title="Wrong Device Type",
            detail=(
                f"Sub-account device type is '{device_type}' but should "
                f"be '2' (ATA device, IP Phone or Softphone). This can "
                f"prevent outbound calls from analog phone adapters."
            ),
            actionable=True,
        )
    return None


def _check_no_voicemail_configured(data: dict[str, Any]) -> AnomalyFlag | None:
    """Flag when DID routing or failovers reference voicemail but none exist."""
    did_config = data.get("did_config")
    if not did_config:
        return None

    voicemails = data.get("voicemails", [])
    vm_ids = {v.get("mailbox", "") for v in voicemails}

    # Collect all voicemail references from routing and failovers
    refs: list[str] = []
    for field in (
        "routing",
        "failover_busy",
        "failover_unreachable",
        "failover_noanswer",
    ):
        val = did_config.get(field, "")
        if val.startswith("vm:"):
            vm_id = val.split(":", 1)[1]
            if vm_id not in vm_ids:
                refs.append(field.replace("_", " ").replace("failover ", ""))

    if refs:
        return AnomalyFlag(
            id="no_voicemail_configured",
            section="DID Configuration",
            severity=AnomalySeverity.WARNING,
            title="Voicemail Box Not Found",
            detail=(
                f"DID references a voicemail box (via {', '.join(refs)}) "
                f"that doesn't exist. Calls routed to voicemail will fail."
            ),
        )
    return None


def _busy_is_the_households_choice(
    data: dict[str, Any], pc_context: dict[str, Any] | None
) -> bool:
    """A number on a busy signal is not a fault when that is where the
    household sends callers who are not on its list: listed callers still
    ring through their own filters. With no contacts nobody can ring, so
    the alarm stands."""
    if not pc_context or "_error" in pc_context or not pc_context.get("enabled"):
        return False
    routing = (data.get("did_config") or {}).get("routing", "")
    return (
        routing == "sys:busy"
        and not pc_context.get("allow_all_callers", False)
        and pc_context.get("after_hours_action") == "busy"
        and bool(pc_context.get("contacts"))
    )


_ANOMALY_CHECKS = [
    _check_routing_to_system,
    _check_not_registered,
    _check_low_balance,
    _check_missing_failovers,
    _check_pop_mismatch,
    _check_high_inbound_failure_rate,
    _check_inbound_unreachable,
    _check_long_registration_interval,
    _check_zero_duration_failures,
    _check_no_inbound_cdr,
    _check_wrong_device_type,
    _check_no_voicemail_configured,
]

_PC_ANOMALY_CHECKS = [
    _check_routing_config_drift,
    _check_missing_filtering_rules,
    _check_missing_time_conditions,
    _check_voicemail_missing,
    _check_tc_schedule_mismatch,
]


# Shown for a part that could not be read for any other reason. The exception
# itself goes to the logs only: its text is Python detail (a pydantic report
# with a docs link, a stack of field names), not something to show a person.
UNREADABLE = "Could not read this part of the phone service"
UNEXPECTED_SHAPE = "Phone service sent an answer in a form we don't recognize"


def friendly_collection_error(exc: BaseException) -> str:
    """Turn a failed read into a plain message, never the exception's text."""
    if is_provider_timeout(exc):
        return "Request timed out while contacting phone service"
    if isinstance(exc, VoipMsIndeterminateError):
        # Never surface raw exception text for transport-level outcomes.
        if exc.reason == IndeterminateReason.CONNECTION_LOST:
            return "Network error while contacting phone service"
        if exc.reason == IndeterminateReason.SERVER_ERROR:
            return "Phone service returned a server error"
        return "Phone service returned an unreadable response"
    if isinstance(exc, (httpx.ConnectError, OSError)):
        return "Could not connect to phone service"
    if isinstance(exc, httpx.HTTPStatusError):
        return f"Phone service returned HTTP {exc.response.status_code}"
    if isinstance(exc, httpx.HTTPError):
        return "Network error while contacting phone service"
    if isinstance(exc, VoipMsError):
        # The carrier's own status code (e.g. ``no_did``) is short and is what
        # its documentation and support use, so it helps whoever reads this.
        return f"Phone service refused the request ({exc.status})"
    if isinstance(exc, (ValidationError, AttributeError, TypeError, KeyError)):
        return UNEXPECTED_SHAPE
    return UNREADABLE


class SnapshotRepository:
    def build_snapshot_data(
        self,
        *,
        did_info: VoipMsDIDsInfoResponse | BaseException,
        sub_accounts: VoipMsSubAccountsResponse | BaseException,
        registration: VoipMsRegistrationStatusResponse | BaseException,
        servers: VoipMsServersInfoResponse | BaseException,
        cdr_inbound: VoipMsCDRResponse | BaseException,
        cdr_all: VoipMsCDRResponse | BaseException,
        balance: VoipMsBalanceAdvancedResponse | BaseException,
        caller_id_filters: VoipMsCallerIDFilteringResponse | BaseException,
        time_conditions: VoipMsTimeConditionsResponse | BaseException,
        ring_groups: VoipMsRingGroupsResponse | BaseException,
        ivrs: VoipMsIVRsResponse | BaseException,
        forwardings: VoipMsForwardingsResponse | BaseException,
        voicemails: VoipMsVoicemailsResponse | BaseException,
        call_huntings: VoipMsCallHuntingsResponse | BaseException,
        queues: VoipMsQueuesResponse | BaseException,
        disas: VoipMsDISAsResponse | BaseException,
        sip_uris: VoipMsSIPURIsResponse | BaseException,
        did: str | None = None,
    ) -> tuple[SnapshotData, dict[str, str]]:
        """Assemble all API results into a SnapshotData model.

        Each parameter is either a successful response or an exception.
        Returns (snapshot_data, collection_errors).
        """
        raw_data: dict[str, Any] = {}
        errors: dict[str, str] = {}

        def _extract(key: str, result: Any) -> Any | None:
            if isinstance(result, BaseException):
                logger.warning("Snapshot collection failed for %s: %s", key, result)
                errors[key] = friendly_collection_error(result)
                return None
            return result

        # Phase 1
        did_resp = _extract("did_config", did_info)
        if did_resp is not None:
            dids = did_resp.dids if hasattr(did_resp, "dids") else []
            raw_data["dids"] = [d.model_dump() for d in dids]
            if dids:
                # Prefer the DID matching the selected phone
                matched = next((d for d in dids if d.did == did), None) if did else None
                raw_data["did_config"] = (matched or dids[0]).model_dump()

        sub_resp = _extract("sub_account_config", sub_accounts)
        if sub_resp is not None:
            accounts = sub_resp.accounts if hasattr(sub_resp, "accounts") else []
            raw_data["sub_accounts"] = [a.model_dump() for a in accounts]
            if accounts:
                raw_data["sub_account_config"] = accounts[0].model_dump()

        def _process(key: str, result: Any, fn: Any) -> None:
            """Extract and process a section, catching shape errors."""
            resp = _extract(key, result)
            if resp is not None:
                try:
                    fn(resp)
                except (AttributeError, TypeError) as exc:
                    logger.warning("Unexpected response shape for %s: %s", key, exc)
                    errors[key] = UNEXPECTED_SHAPE

        _process(
            "registration",
            registration,
            lambda resp: raw_data.update(
                {
                    "registration": {
                        "registered": resp.registered,
                        "registrations": [r.model_dump() for r in resp.registrations],
                    },
                    "registrations": [r.model_dump() for r in resp.registrations],
                }
            ),
        )

        _process(
            "server_info",
            servers,
            lambda resp: raw_data.__setitem__(
                "server_info", [s.model_dump() for s in resp.servers]
            ),
        )

        # Phase 2 — filter CDR by selected DID when provided.
        # For incoming calls, `destination` is the DID that was called.
        def _filter_cdr(
            records: list[Any],
        ) -> list[Any]:
            if not did:
                return records
            return [c for c in records if c.destination == did]

        _process(
            "cdr_inbound",
            cdr_inbound,
            lambda resp: raw_data.__setitem__(
                "cdr_inbound",
                [c.model_dump() for c in _filter_cdr(resp.cdr)],
            ),
        )

        _process(
            "cdr_all",
            cdr_all,
            lambda resp: raw_data.__setitem__(
                "cdr_all",
                [c.model_dump() for c in _filter_cdr(resp.cdr)],
            ),
        )

        # Phase 3
        _process(
            "balance",
            balance,
            lambda resp: raw_data.__setitem__("balance", resp.balance.model_dump()),
        )

        # Phase 4
        _process(
            "caller_id_filters",
            caller_id_filters,
            lambda resp: raw_data.__setitem__(
                "caller_id_filters",
                [f.model_dump() for f in resp.filtering],
            ),
        )

        _process(
            "time_conditions",
            time_conditions,
            lambda resp: raw_data.__setitem__(
                "time_conditions",
                [t.model_dump() for t in resp.timeconditions],
            ),
        )

        _process(
            "ring_groups",
            ring_groups,
            lambda resp: raw_data.__setitem__(
                "ring_groups",
                [r.model_dump() for r in resp.ring_groups],
            ),
        )

        _process(
            "ivrs",
            ivrs,
            lambda resp: raw_data.__setitem__(
                "ivrs", [i.model_dump() for i in resp.ivrs]
            ),
        )

        _process(
            "forwardings",
            forwardings,
            lambda resp: raw_data.__setitem__(
                "forwardings",
                [f.model_dump() for f in resp.forwardings],
            ),
        )

        _process(
            "voicemails",
            voicemails,
            lambda resp: raw_data.__setitem__(
                "voicemails",
                [v.model_dump() for v in resp.voicemails],
            ),
        )

        _process(
            "call_huntings",
            call_huntings,
            lambda resp: raw_data.__setitem__(
                "call_huntings",
                [c.model_dump() for c in resp.callhuntings],
            ),
        )

        _process(
            "queues",
            queues,
            lambda resp: raw_data.__setitem__(
                "queues", [q.model_dump() for q in resp.queues]
            ),
        )

        _process(
            "disas",
            disas,
            lambda resp: raw_data.__setitem__(
                "disas", [d.model_dump() for d in resp.disas]
            ),
        )

        _process(
            "sip_uris",
            sip_uris,
            lambda resp: raw_data.__setitem__(
                "sip_uris", [s.model_dump() for s in resp.sipuris]
            ),
        )

        return SnapshotData(**raw_data), errors

    def extract_did(
        self,
        did_info: VoipMsDIDsInfoResponse | BaseException,
        sub_account: str,
    ) -> str:
        """Extract the primary DID number from getDIDsInfo results."""
        if isinstance(did_info, BaseException) or not hasattr(did_info, "dids"):
            return ""
        for did in did_info.dids:
            if did.routing == f"account:{sub_account}":
                return did.did
        if did_info.dids:
            return did_info.dids[0].did
        return ""

    def compute_anomalies(
        self,
        snapshot_data: SnapshotData,
        parental_controls_context: dict[str, Any] | None = None,
    ) -> list[AnomalyFlag]:
        """Run all anomaly checks against snapshot data."""
        data = snapshot_data.model_dump()
        flags: list[AnomalyFlag] = []
        for check in _ANOMALY_CHECKS:
            flag = check(data)
            if flag is None:
                continue
            if flag.id == "routing_to_system" and _busy_is_the_households_choice(
                data, parental_controls_context
            ):
                continue
            flags.append(flag)

        # If PC context failed to load, flag it and skip PC checks
        if parental_controls_context and "_error" in parental_controls_context:
            flags.append(
                AnomalyFlag(
                    id="pc_context_load_failure",
                    section="Parental Controls",
                    severity=AnomalySeverity.WARNING,
                    title="Parental Controls Data Unavailable",
                    detail=str(parental_controls_context["_error"]),
                )
            )
            return flags

        for check in _PC_ANOMALY_CHECKS:
            flag = check(data, parental_controls_context)
            if flag is not None:
                flags.append(flag)
        return flags

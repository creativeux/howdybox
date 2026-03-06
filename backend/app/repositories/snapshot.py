import logging
from decimal import Decimal, InvalidOperation
from typing import Any

from app.models.cdr import VoipMsCDRResponse
from app.models.diagnostics import (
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
from app.models.snapshot import AnomalyFlag, AnomalySeverity, SnapshotData

logger = logging.getLogger(__name__)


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
]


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
                errors[key] = str(result)
                return None
            return result

        # Phase 1
        did_resp = _extract("did_config", did_info)
        if did_resp is not None:
            dids = did_resp.dids if hasattr(did_resp, "dids") else []
            raw_data["dids"] = [d.model_dump() for d in dids]
            if dids:
                raw_data["did_config"] = dids[0].model_dump()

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
                    errors[key] = f"Unexpected response: {exc}"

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

        # Phase 2
        _process(
            "cdr_inbound",
            cdr_inbound,
            lambda resp: raw_data.__setitem__(
                "cdr_inbound", [c.model_dump() for c in resp.cdr]
            ),
        )

        _process(
            "cdr_all",
            cdr_all,
            lambda resp: raw_data.__setitem__(
                "cdr_all", [c.model_dump() for c in resp.cdr]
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

    def compute_anomalies(self, snapshot_data: SnapshotData) -> list[AnomalyFlag]:
        """Run all anomaly checks against snapshot data."""
        data = snapshot_data.model_dump()
        flags: list[AnomalyFlag] = []
        for check in _ANOMALY_CHECKS:
            flag = check(data)
            if flag is not None:
                flags.append(flag)
        return flags

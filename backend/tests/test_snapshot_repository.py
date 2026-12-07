import pytest

from app.models.snapshot import AnomalySeverity, SnapshotData
from app.repositories.voipms.models.cdr import VoipMsCDREntry, VoipMsCDRResponse
from app.repositories.voipms.models.diagnostics import (
    VoipMsBalanceAdvancedResponse,
    VoipMsBalanceDetail,
    VoipMsCallerIDFilteringResponse,
    VoipMsCallHuntingsResponse,
    VoipMsDIDInfo,
    VoipMsDIDsInfoResponse,
    VoipMsDISAsResponse,
    VoipMsForwardingsResponse,
    VoipMsIVRsResponse,
    VoipMsQueuesResponse,
    VoipMsRegistrationEntry,
    VoipMsRegistrationStatusResponse,
    VoipMsRingGroupsResponse,
    VoipMsServersInfoResponse,
    VoipMsSIPURIsResponse,
    VoipMsSubAccount,
    VoipMsSubAccountsResponse,
    VoipMsTimeConditionsResponse,
    VoipMsVoicemailsResponse,
)
from app.repositories.voipms.snapshot import (
    SnapshotRepository,
    _check_high_inbound_failure_rate,
    _check_inbound_unreachable,
    _check_long_registration_interval,
    _check_low_balance,
    _check_missing_failovers,
    _check_no_inbound_cdr,
    _check_not_registered,
    _check_pop_mismatch,
    _check_routing_to_system,
    _check_wrong_device_type,
    _check_zero_duration_failures,
)


@pytest.fixture
def repo():
    return SnapshotRepository()


def _healthy_api_results():
    """Build a full set of successful API responses."""
    return {
        "did_info": VoipMsDIDsInfoResponse(
            status="success",
            dids=[
                VoipMsDIDInfo(
                    did="5551234567",
                    routing="account:100000_VoIP",
                    pop="1",
                    failover_busy="vm:1",
                    failover_unreachable="vm:1",
                    failover_noanswer="vm:1",
                )
            ],
        ),
        "sub_accounts": VoipMsSubAccountsResponse(
            status="success",
            accounts=[VoipMsSubAccount(account="100000_VoIP")],
        ),
        "registration": VoipMsRegistrationStatusResponse(
            status="success",
            registered="yes",
            registrations=[
                VoipMsRegistrationEntry(
                    server_name="denver1.voip.ms",
                    server_pop="1",
                )
            ],
        ),
        "servers": VoipMsServersInfoResponse(
            status="success",
            servers=[],
        ),
        "cdr_inbound": VoipMsCDRResponse(
            status="success",
            cdr=[
                VoipMsCDREntry(
                    date="2026-03-05",
                    callerid="5559999999",
                    destination="5551234567",
                    description="test",
                    account="100000_VoIP",
                    disposition="ANSWERED",
                    duration="00:01:30",
                    seconds=90,
                    rate="0.01",
                    total="0.02",
                    uniqueid="abc123",
                )
            ],
        ),
        "cdr_all": VoipMsCDRResponse(status="success", cdr=[]),
        "balance": VoipMsBalanceAdvancedResponse(
            status="success",
            balance=VoipMsBalanceDetail(
                current_balance="25.43",
                spent_total="12.50",
                calls_total=42,
                time_total="01:23:45",
                spent_today="1.20",
                calls_today=3,
                time_today="00:05:12",
            ),
        ),
        "caller_id_filters": VoipMsCallerIDFilteringResponse(status="no_filtering"),
        "time_conditions": VoipMsTimeConditionsResponse(status="no_timecondition"),
        "ring_groups": VoipMsRingGroupsResponse(status="no_ringgroup"),
        "ivrs": VoipMsIVRsResponse(status="no_ivr"),
        "forwardings": VoipMsForwardingsResponse(status="no_forwarding"),
        "voicemails": VoipMsVoicemailsResponse(status="no_voicemail"),
        "call_huntings": VoipMsCallHuntingsResponse(status="no_callhunting"),
        "queues": VoipMsQueuesResponse(status="no_queue"),
        "disas": VoipMsDISAsResponse(status="no_disa"),
        "sip_uris": VoipMsSIPURIsResponse(status="no_sipuri"),
    }


# --- build_snapshot_data ---


def test_build_snapshot_data_all_success(repo):
    results = _healthy_api_results()
    snapshot_data, errors = repo.build_snapshot_data(**results)
    assert errors == {}
    assert isinstance(snapshot_data, SnapshotData)
    assert snapshot_data.did_config.did == "5551234567"
    assert snapshot_data.registration.registered == "yes"
    assert snapshot_data.balance.current_balance == "25.43"
    assert len(snapshot_data.cdr_inbound) == 1


def test_build_snapshot_data_handles_exceptions(repo):
    results = _healthy_api_results()
    results["balance"] = TimeoutError("Connection timed out")
    results["cdr_inbound"] = ConnectionError("DNS failure")

    snapshot_data, errors = repo.build_snapshot_data(**results)
    assert "balance" in errors
    assert "cdr_inbound" in errors
    assert snapshot_data.balance is None
    assert snapshot_data.cdr_inbound == []
    # Other fields should still be present
    assert snapshot_data.did_config.did == "5551234567"


# --- extract_did ---


def test_extract_did_matching_sub_account(repo):
    results = _healthy_api_results()
    did = repo.extract_did(results["did_info"], "100000_VoIP")
    assert did == "5551234567"


def test_extract_did_no_match_uses_first(repo):
    results = _healthy_api_results()
    did = repo.extract_did(results["did_info"], "other_account")
    assert did == "5551234567"


def test_extract_did_exception_returns_empty(repo):
    did = repo.extract_did(TimeoutError("fail"), "100000_VoIP")
    assert did == ""


# --- Anomaly flag tests ---


def test_flag_not_registered():
    flag = _check_not_registered({"registration": {"registered": "no"}})
    assert flag is not None
    assert flag.severity == AnomalySeverity.CRITICAL
    assert flag.id == "not_registered"
    assert flag.actionable is False


def test_flag_not_registered_healthy():
    flag = _check_not_registered({"registration": {"registered": "yes"}})
    assert flag is None


def test_flag_not_registered_missing_key():
    flag = _check_not_registered({})
    assert flag is None


def test_flag_pop_mismatch():
    flag = _check_pop_mismatch(
        {
            "did_config": {"pop": "1"},
            "registrations": [{"server_pop": "2"}],
        }
    )
    assert flag is not None
    assert flag.id == "pop_mismatch"
    assert flag.severity == AnomalySeverity.WARNING


def test_flag_pop_mismatch_healthy():
    flag = _check_pop_mismatch(
        {
            "did_config": {"pop": "1"},
            "registrations": [{"server_pop": "1"}],
        }
    )
    assert flag is None


def test_flag_pop_mismatch_no_registrations():
    flag = _check_pop_mismatch({"did_config": {"pop": "1"}, "registrations": []})
    assert flag is None


def test_flag_pop_mismatch_no_did_config():
    flag = _check_pop_mismatch({"registrations": [{"server_pop": "2"}]})
    assert flag is None


def test_flag_zero_balance():
    flag = _check_low_balance({"balance": {"current_balance": "0.00"}})
    assert flag is not None
    assert flag.severity == AnomalySeverity.CRITICAL
    assert flag.id == "zero_balance"


def test_flag_low_balance():
    flag = _check_low_balance({"balance": {"current_balance": "0.75"}})
    assert flag is not None
    assert flag.severity == AnomalySeverity.WARNING
    assert flag.id == "low_balance"


def test_flag_negative_balance():
    flag = _check_low_balance({"balance": {"current_balance": "-5.00"}})
    assert flag is not None
    assert flag.severity == AnomalySeverity.CRITICAL
    assert flag.id == "zero_balance"


def test_flag_balance_at_boundary():
    """$1.00 exactly is <= 1.0, so it should trigger low_balance."""
    flag = _check_low_balance({"balance": {"current_balance": "1.00"}})
    assert flag is not None
    assert flag.severity == AnomalySeverity.WARNING
    assert flag.id == "low_balance"


def test_flag_balance_just_above_boundary():
    flag = _check_low_balance({"balance": {"current_balance": "1.01"}})
    assert flag is None


def test_flag_balance_healthy():
    flag = _check_low_balance({"balance": {"current_balance": "25.00"}})
    assert flag is None


def test_flag_balance_missing_key():
    flag = _check_low_balance({})
    assert flag is None


def test_flag_missing_failovers():
    flag = _check_missing_failovers(
        {
            "did_config": {
                "failover_busy": "",
                "failover_unreachable": "vm:1",
                "failover_noanswer": "",
            }
        }
    )
    assert flag is not None
    assert flag.id == "missing_failovers"
    assert flag.severity == AnomalySeverity.WARNING
    assert "busy" in flag.detail
    assert "no answer" in flag.detail
    assert "unreachable" not in flag.detail


def test_flag_missing_failovers_all_missing():
    flag = _check_missing_failovers(
        {
            "did_config": {
                "failover_busy": "",
                "failover_unreachable": "",
                "failover_noanswer": "",
            }
        }
    )
    assert flag is not None
    assert "busy" in flag.detail
    assert "unreachable" in flag.detail
    assert "no answer" in flag.detail


def test_flag_missing_failovers_no_did_config():
    flag = _check_missing_failovers({})
    assert flag is None


def test_flag_missing_failovers_healthy():
    flag = _check_missing_failovers(
        {
            "did_config": {
                "failover_busy": "vm:1",
                "failover_unreachable": "vm:1",
                "failover_noanswer": "vm:1",
            }
        }
    )
    assert flag is None


@pytest.mark.parametrize(
    "routing",
    ["sys:busy", "sys:hangup", "sys:noservice", "sys:disconnected"],
)
def test_flag_routing_to_system(routing):
    flag = _check_routing_to_system({"did_config": {"routing": routing}})
    assert flag is not None
    assert flag.id == "routing_to_system"
    assert flag.severity == AnomalySeverity.CRITICAL
    assert routing in flag.detail


def test_flag_routing_to_system_healthy():
    flag = _check_routing_to_system({"did_config": {"routing": "account:100000_VoIP"}})
    assert flag is None


def test_flag_routing_to_system_no_did_config():
    flag = _check_routing_to_system({})
    assert flag is None


def test_flag_high_inbound_failure_rate():
    cdr = [
        {"disposition": "FAILED"},
        {"disposition": "FAILED"},
        {"disposition": "FAILED"},
        {"disposition": "ANSWERED"},
    ]
    flag = _check_high_inbound_failure_rate({"cdr_inbound": cdr})
    assert flag is not None
    assert flag.severity == AnomalySeverity.WARNING


def test_flag_high_inbound_failure_rate_healthy():
    cdr = [
        {"disposition": "ANSWERED"},
        {"disposition": "ANSWERED"},
        {"disposition": "ANSWERED"},
        {"disposition": "FAILED"},
    ]
    flag = _check_high_inbound_failure_rate({"cdr_inbound": cdr})
    assert flag is None


def test_flag_high_inbound_failure_rate_at_boundary():
    """Exactly 50% failure rate should NOT trigger (> 0.5 required)."""
    cdr = [
        {"disposition": "FAILED"},
        {"disposition": "FAILED"},
        {"disposition": "ANSWERED"},
        {"disposition": "ANSWERED"},
    ]
    flag = _check_high_inbound_failure_rate({"cdr_inbound": cdr})
    assert flag is None


def test_flag_high_inbound_failure_rate_small_sample():
    cdr = [{"disposition": "FAILED"}, {"disposition": "FAILED"}]
    flag = _check_high_inbound_failure_rate({"cdr_inbound": cdr})
    assert flag is None  # below min sample size


def test_flag_high_inbound_failure_rate_no_cdr():
    flag = _check_high_inbound_failure_rate({"cdr_inbound": []})
    assert flag is None


def test_flag_no_inbound_cdr():
    flag = _check_no_inbound_cdr({"cdr_inbound": []})
    assert flag is not None
    assert flag.severity == AnomalySeverity.INFO


def test_flag_no_inbound_cdr_healthy():
    flag = _check_no_inbound_cdr({"cdr_inbound": [{"disposition": "ANSWERED"}]})
    assert flag is None


# --- Inbound unreachable ---


def test_flag_inbound_unreachable():
    cdr = [
        {
            "disposition": "NO ANSWER",
            "description": "Channel not available → Failover Unreachable",
        },
        {
            "disposition": "NO ANSWER",
            "description": "Channel not available → Failover Unreachable",
        },
        {
            "disposition": "NO ANSWER",
            "description": "Channel not available → Failover Unreachable",
        },
        {"disposition": "ANSWERED", "description": "Answered"},
    ]
    flag = _check_inbound_unreachable({"cdr_inbound": cdr})
    assert flag is not None
    assert flag.severity == AnomalySeverity.CRITICAL
    assert flag.id == "inbound_unreachable"
    assert "3/4" in flag.detail


def test_flag_inbound_unreachable_healthy():
    cdr = [
        {"disposition": "ANSWERED", "description": "Answered"},
        {"disposition": "ANSWERED", "description": "Answered"},
        {"disposition": "ANSWERED", "description": "Answered"},
        {
            "disposition": "NO ANSWER",
            "description": "No answer → Failover No Answer",
        },
    ]
    flag = _check_inbound_unreachable({"cdr_inbound": cdr})
    assert flag is None


def test_flag_inbound_unreachable_below_threshold():
    """1/4 unreachable = 25%, threshold is >= 25% so this triggers."""
    cdr = [
        {
            "disposition": "NO ANSWER",
            "description": "Channel not available",
        },
        {"disposition": "ANSWERED", "description": "Answered"},
        {"disposition": "ANSWERED", "description": "Answered"},
        {"disposition": "ANSWERED", "description": "Answered"},
    ]
    flag = _check_inbound_unreachable({"cdr_inbound": cdr})
    assert flag is not None
    assert flag.id == "inbound_unreachable"


def test_flag_inbound_unreachable_just_under_threshold():
    """1/5 = 20%, below 25% threshold — should not trigger."""
    cdr = [
        {
            "disposition": "NO ANSWER",
            "description": "Channel not available",
        },
        {"disposition": "ANSWERED", "description": "Answered"},
        {"disposition": "ANSWERED", "description": "Answered"},
        {"disposition": "ANSWERED", "description": "Answered"},
        {"disposition": "ANSWERED", "description": "Answered"},
    ]
    flag = _check_inbound_unreachable({"cdr_inbound": cdr})
    assert flag is None


def test_flag_inbound_unreachable_small_sample():
    cdr = [
        {
            "disposition": "NO ANSWER",
            "description": "Channel not available",
        }
    ]
    flag = _check_inbound_unreachable({"cdr_inbound": cdr})
    assert flag is None


# --- Long registration interval ---


def test_flag_long_registration_interval():
    flag = _check_long_registration_interval(
        {"sub_account_config": {"max_expiry": "3600"}}
    )
    assert flag is not None
    assert flag.id == "long_registration_interval"
    assert flag.actionable is True
    assert "3600s" in flag.detail
    assert "60 minutes" in flag.detail


def test_flag_long_registration_interval_at_boundary():
    """Exactly 300s should NOT trigger (> 300 required)."""
    flag = _check_long_registration_interval(
        {"sub_account_config": {"max_expiry": "300"}}
    )
    assert flag is None


def test_flag_long_registration_interval_just_above():
    flag = _check_long_registration_interval(
        {"sub_account_config": {"max_expiry": "301"}}
    )
    assert flag is not None
    assert flag.id == "long_registration_interval"


def test_flag_long_registration_interval_healthy():
    flag = _check_long_registration_interval(
        {"sub_account_config": {"max_expiry": "120"}}
    )
    assert flag is None


def test_flag_long_registration_interval_missing():
    flag = _check_long_registration_interval({})
    assert flag is None


# --- Zero-duration failures ---


def test_flag_zero_duration_failures():
    cdr = [
        {"disposition": "NO ANSWER", "seconds": 0},
        {"disposition": "BUSY", "seconds": 0},
        {"disposition": "FAILED", "seconds": 0},
        {"disposition": "ANSWERED", "seconds": 90},
    ]
    flag = _check_zero_duration_failures({"cdr_inbound": cdr})
    assert flag is not None
    assert flag.id == "zero_duration_failures"
    assert "3 failed" in flag.detail


def test_flag_zero_duration_failures_mixed():
    """Some failures have nonzero duration — don't flag."""
    cdr = [
        {"disposition": "NO ANSWER", "seconds": 15},
        {"disposition": "NO ANSWER", "seconds": 0},
        {"disposition": "FAILED", "seconds": 0},
        {"disposition": "ANSWERED", "seconds": 90},
    ]
    flag = _check_zero_duration_failures({"cdr_inbound": cdr})
    assert flag is None


def test_flag_zero_duration_failures_small_sample():
    cdr = [
        {"disposition": "FAILED", "seconds": 0},
        {"disposition": "ANSWERED", "seconds": 90},
    ]
    flag = _check_zero_duration_failures({"cdr_inbound": cdr})
    assert flag is None


# --- Wrong device type ---


@pytest.mark.parametrize("device_type", ["1", "3"])
def test_flag_wrong_device_type(device_type):
    flag = _check_wrong_device_type(
        {"sub_account_config": {"device_type": device_type}}
    )
    assert flag is not None
    assert flag.id == "wrong_device_type"
    assert flag.severity == AnomalySeverity.WARNING
    assert flag.actionable is True
    assert "ATA device" in flag.detail


def test_flag_wrong_device_type_healthy():
    flag = _check_wrong_device_type({"sub_account_config": {"device_type": "2"}})
    assert flag is None


def test_flag_wrong_device_type_missing():
    flag = _check_wrong_device_type({})
    assert flag is None


def test_flag_wrong_device_type_empty():
    flag = _check_wrong_device_type({"sub_account_config": {"device_type": ""}})
    assert flag is None


# --- compute_anomalies integration ---


def test_compute_anomalies_healthy_returns_empty(repo):
    results = _healthy_api_results()
    snapshot_data, _ = repo.build_snapshot_data(**results)
    anomalies = repo.compute_anomalies(snapshot_data)
    # Healthy data should have no critical/warning flags
    # (may have "no_inbound_cdr" info if only 1 CDR entry — that's fine)
    critical = [a for a in anomalies if a.severity == AnomalySeverity.CRITICAL]
    assert len(critical) == 0


def _busy_household(**overrides):
    ctx = {
        "enabled": True,
        "sub_account_id": "100000_VoIP",
        "voicemail_id": "1",
        "allow_all_callers": False,
        "after_hours_action": "busy",
        "timezone": "America/New_York",
        "contacts": [{"phone_number": "5559876543", "provider_ref": "77"}],
        "schedules": [],
    }
    ctx.update(overrides)
    return ctx


def _on_busy(repo):
    results = _healthy_api_results()
    results["did_info"].dids[0].routing = "sys:busy"
    snapshot_data, _ = repo.build_snapshot_data(**results)
    return snapshot_data


def test_busy_chosen_for_unlisted_callers_is_not_a_fault(repo):
    ids = {a.id for a in repo.compute_anomalies(_on_busy(repo), _busy_household())}
    assert "routing_to_system" not in ids


@pytest.mark.parametrize(
    "overrides",
    [
        {"contacts": []},  # nobody can ring at all
        {"allow_all_callers": True},  # everyone should ring
        {"after_hours_action": "voicemail"},  # not what they chose
        {"enabled": False},
    ],
)
def test_busy_is_still_a_fault_otherwise(repo, overrides):
    ctx = _busy_household(**overrides)
    ids = {a.id for a in repo.compute_anomalies(_on_busy(repo), ctx)}
    assert "routing_to_system" in ids


def test_busy_with_no_household_settings_is_a_fault(repo):
    ids = {a.id for a in repo.compute_anomalies(_on_busy(repo))}
    assert "routing_to_system" in ids


def test_a_response_in_the_wrong_shape_reads_plainly():
    # The real case: getBalance answered "success" without a balance.
    from pydantic import ValidationError

    from app.repositories.voipms.models.diagnostics import (
        VoipMsBalanceAdvancedResponse,
    )
    from app.repositories.voipms.snapshot import friendly_collection_error

    with pytest.raises(ValidationError) as caught:
        VoipMsBalanceAdvancedResponse(status="success")
    message = friendly_collection_error(caught.value)
    assert message == "Phone service sent an answer in a form we don't recognize"
    assert "pydantic" not in message


def test_a_refusal_names_the_carrier_status_only():
    from app.clients.voipms import VoipMsError
    from app.repositories.voipms.snapshot import friendly_collection_error

    message = friendly_collection_error(VoipMsError("no_did", "some detail"))
    assert message == "Phone service refused the request (no_did)"


def test_anything_else_never_shows_its_text():
    from app.repositories.voipms.snapshot import friendly_collection_error

    message = friendly_collection_error(RuntimeError("secret internals"))
    assert "secret" not in message

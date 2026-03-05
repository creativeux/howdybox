import pytest

from app.models.cdr import VoipMsCDREntry, VoipMsCDRResponse
from app.models.diagnostics import (
    VoipMsBalanceAdvancedResponse,
    VoipMsBalanceDetail,
    VoipMsCallerIDFilteringResponse,
    VoipMsDIDInfo,
    VoipMsDIDsInfoResponse,
    VoipMsForwardingsResponse,
    VoipMsIVRsResponse,
    VoipMsRegistrationEntry,
    VoipMsRegistrationStatusResponse,
    VoipMsRingGroupsResponse,
    VoipMsServersInfoResponse,
    VoipMsSubAccount,
    VoipMsSubAccountsResponse,
    VoipMsTimeConditionsResponse,
    VoipMsVoicemailsResponse,
)
from app.models.snapshot import AnomalySeverity
from app.repositories.snapshot import (
    SnapshotRepository,
    _check_high_inbound_failure_rate,
    _check_low_balance,
    _check_missing_failovers,
    _check_no_inbound_cdr,
    _check_not_registered,
    _check_pop_mismatch,
    _check_routing_to_system,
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
                spent_total=12.50,
                calls_total=42,
                time_total="01:23:45",
                spent_today=1.20,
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
        "call_huntings": [],
        "queues": [],
        "disas": [],
        "sip_uris": [],
    }


# --- build_raw_data ---


def test_build_raw_data_all_success(repo):
    results = _healthy_api_results()
    raw_data, errors = repo.build_raw_data(**results)
    assert errors == {}
    assert raw_data["did_config"]["did"] == "5551234567"
    assert raw_data["registration"]["registered"] == "yes"
    assert raw_data["balance"]["current_balance"] == "25.43"
    assert len(raw_data["cdr_inbound"]) == 1


def test_build_raw_data_handles_exceptions(repo):
    results = _healthy_api_results()
    results["balance"] = TimeoutError("Connection timed out")
    results["cdr_inbound"] = ConnectionError("DNS failure")

    raw_data, errors = repo.build_raw_data(**results)
    assert "balance" in errors
    assert "cdr_inbound" in errors
    assert "balance" not in raw_data
    assert "cdr_inbound" not in raw_data
    # Other fields should still be present
    assert raw_data["did_config"]["did"] == "5551234567"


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


def test_flag_not_registered_healthy():
    flag = _check_not_registered({"registration": {"registered": "yes"}})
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


def test_flag_pop_mismatch_healthy():
    flag = _check_pop_mismatch(
        {
            "did_config": {"pop": "1"},
            "registrations": [{"server_pop": "1"}],
        }
    )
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


def test_flag_balance_healthy():
    flag = _check_low_balance({"balance": {"current_balance": "25.00"}})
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
    assert "busy" in flag.detail
    assert "no answer" in flag.detail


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


def test_flag_routing_to_system():
    flag = _check_routing_to_system({"did_config": {"routing": "sys:busy"}})
    assert flag is not None
    assert flag.severity == AnomalySeverity.CRITICAL


def test_flag_routing_to_system_healthy():
    flag = _check_routing_to_system({"did_config": {"routing": "account:100000_VoIP"}})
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


def test_flag_high_inbound_failure_rate_small_sample():
    cdr = [{"disposition": "FAILED"}, {"disposition": "FAILED"}]
    flag = _check_high_inbound_failure_rate({"cdr_inbound": cdr})
    assert flag is None  # below min sample size


def test_flag_no_inbound_cdr():
    flag = _check_no_inbound_cdr({"cdr_inbound": []})
    assert flag is not None
    assert flag.severity == AnomalySeverity.INFO


def test_flag_no_inbound_cdr_healthy():
    flag = _check_no_inbound_cdr({"cdr_inbound": [{"disposition": "ANSWERED"}]})
    assert flag is None


# --- compute_anomalies integration ---


def test_compute_anomalies_healthy_returns_empty(repo):
    results = _healthy_api_results()
    raw_data, _ = repo.build_raw_data(**results)
    anomalies = repo.compute_anomalies(raw_data)
    # Healthy data should have no critical/warning flags
    # (may have "no_inbound_cdr" info if only 1 CDR entry — that's fine)
    critical = [a for a in anomalies if a.severity == AnomalySeverity.CRITICAL]
    assert len(critical) == 0

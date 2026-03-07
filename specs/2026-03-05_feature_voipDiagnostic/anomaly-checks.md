# Diagnostic Snapshot Anomaly Checks

Source: `backend/app/repositories/snapshot.py`
Tests: `backend/tests/test_snapshot_repository.py`

Each check is a pure function `(raw_data: dict) -> AnomalyFlag | None` registered in `_ANOMALY_CHECKS`.

## Active Checks

| ID | Severity | Threshold / Condition | What it detects |
|----|----------|----------------------|-----------------|
| `routing_to_system` | CRITICAL | DID `routing` is `sys:busy`, `sys:hangup`, `sys:noservice`, or `sys:disconnected` | DID routes all incoming calls to a system busy/disconnect tone |
| `not_registered` | CRITICAL | `registration.registered != "yes"` | Phone is not registered with VoIP.ms — cannot make or receive calls |
| `zero_balance` | CRITICAL | `balance.current_balance <= 0` | Account balance is zero or negative — calls may be suspended |
| `low_balance` | WARNING | `balance.current_balance <= 1.00` (and > 0) | Account balance is low |
| `missing_failovers` | WARNING | Any of `failover_busy`, `failover_unreachable`, `failover_noanswer` is empty | Callers may get dead air if phone is unavailable |
| `pop_mismatch` | WARNING | `did_config.pop != registrations[0].server_pop` | DID and phone are on different POP servers — may cause routing issues |
| `high_inbound_failure_rate` | WARNING | >50% failure rate with >= 3 inbound calls | Most inbound calls are not being answered |
| `inbound_unreachable` | CRITICAL | >= 25% of inbound calls have "Channel not available" or "Failover Unreachable" in CDR description, with >= 3 calls | VoIP.ms is routing correctly but cannot reach the phone — likely NAT/firewall issue |
| `long_registration_interval` | WARNING | `sub_account_config.max_expiry > 300` seconds | Registration interval too long for NAT — pinhole may close between re-registrations |
| `zero_duration_failures` | WARNING | ALL failed inbound calls have `seconds == 0`, with >= 3 failures | Failed calls never connected to the phone at all — network path issue |
| `no_inbound_cdr` | INFO | No inbound CDR records in last 48 hours | Informational — no inbound call data to analyze |
| `wrong_device_type` | WARNING | `sub_account_config.device_type != "2"` | Sub-account device type is not "ATA device, IP Phone or Softphone" — can prevent outbound calls from analog adapters |

## Removed Checks

| ID | Reason for removal |
|----|-------------------|
| `server_not_recommended` | VoIP.ms `server_recommended` field is deprecated — always returns "No" for all 66 servers |
| `inbound_success_near_outbound` | Correlation-based (successful inbound near outbound activity suggesting NAT timeout) — too speculative to be actionable |

## Test Coverage

Each check has tests for:
- **Trigger**: condition met → correct flag with id, severity, detail content
- **Healthy**: condition not met → `None`
- **Boundary**: threshold values tested at exact boundary (e.g., $1.00, 50%, 25%, 300s)
- **Missing data**: graceful `None` when expected keys are absent
- **Variants**: parametrized tests where multiple values trigger (e.g., all 4 `sys:*` routes)

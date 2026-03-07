# Diagnostics Routing Logic Tree — Parental Controls Integration

## Overview

After parental controls implementation, DID routing changed from always `account:<sub>` to potentially `vm:<vm_id>` (voicemail) or `tc:<tc_id>` (time condition). The diagnostics card determines status via `_resolves_to_sub_account()` which recursively follows routing chains. This breaks for certain parental control configurations.

## All DID Routing Scenarios

| # | Scenario | DID Routing Set To |
|---|----------|-------------------|
| 1 | No parental controls configured | `account:<sub_id>` |
| 2 | Controls **disabled** | `account:<sub_id>` |
| 3 | Controls enabled, `allow_all=true`, no schedules | `account:<sub_id>` |
| 4 | Controls enabled, `allow_all=false`, no schedules | `vm:<vm_id>` |
| 5 | Controls enabled, 1 schedule (weekday or weekend) | `tc:<tc_id>` |
| 6 | Controls enabled, 2 schedules (weekday + weekend) | `tc:<weekday_tc_id>` |

### Time Condition Internals (Scenarios 5 & 6)

**Single schedule TC:**
- `routing_match` = `account:<sub_id>` (during active hours → ring phone)
- `routing_nomatch` = `vm:<vm_id>` (after_hours=voicemail) OR `sys:busy` (after_hours=busy)

**Two schedules (weekday TC chains to weekend TC):**
- Weekday TC: `routing_match` = `account:<sub_id>`, `routing_nomatch` = `tc:<weekend_tc_id>`
- Weekend TC: `routing_match` = `account:<sub_id>`, `routing_nomatch` = `vm:<vm_id>` or `sys:busy`

### CallerID Filtering (Parallel Path)

When parental controls are enabled and `allow_all=false`, CallerIDFiltering rules route allowlisted callers to `account:<sub_id>`, **bypassing** the DID's default routing entirely. This is invisible to `_resolves_to_sub_account()`.

## Current `_resolves_to_sub_account()` Results per Scenario

| # | DID Routing | TC Fetched? | `routes_to_sub_account` | `is_active` | Correct? | Issue |
|---|-------------|-------------|------------------------|-------------|----------|-------|
| 1 | `account:<sub>` | N/A | **true** | **true** | Yes | — |
| 2 | `account:<sub>` | N/A | **true** | **true** | Yes | — |
| 3 | `account:<sub>` | N/A | **true** | **true** | Yes | — |
| 4 | `vm:<vm_id>` | N/A | **false** | **false** | **NO** | Phone works for allowlisted callers via filtering rules. Shows red/inactive. |
| 5 | `tc:<id>` | Yes | **true** | **true** | Yes | Match path → `account:<sub>` resolves. |
| 5e | `tc:<id>` | No (fetch failed) | **false** | **false** | **NO** | TC fetch exception → no time_conditions → returns false. |
| 6 | `tc:<weekday>` | Yes | **true** | **true** | Yes | Weekday match path → `account:<sub>` resolves immediately. |
| 6e | `tc:<weekday>` | No (fetch failed) | **false** | **false** | **NO** | Same as 5e. |

### Summary of Broken Scenarios

1. **Scenario 4** (`vm:<vm_id>` routing): The DID default routes to voicemail, but CallerIDFiltering rules route allowlisted callers to the sub-account. Diagnostics shows red/inactive because `_resolves_to_sub_account` doesn't know about filtering rules.

2. **Scenarios 5e/6e** (TC fetch failure): If `get_time_conditions()` throws, the fallback is the initial evaluation without TC data, which returns false for any `tc:` routing. The card shows red/inactive even though routing is correctly configured.

## Complete Logic Tree

```
DID Routing Target
├── "account:<sub>" → routes_to_sub = TRUE, routing_mode = DIRECT
│
├── "vm:<vm_id>" → [Parental controls enabled, no schedule, filtering active]
│   ├── CallerID filtering rules exist for this DID?
│   │   ├── YES → routing_mode = FILTERED_ONLY, routes_to_sub = TRUE
│   │   │         Phone reachable by allowlisted callers only
│   │   └── NO  → routing_mode = UNREACHABLE, routes_to_sub = FALSE
│   │             Phone truly unreachable
│   └── Current behavior: always UNREACHABLE (misreports scenario 4)
│
├── "tc:<tc_id>" → [Time condition routing]
│   ├── Can fetch time conditions from VoIP.ms?
│   │   ├── YES → Follow TC chain recursively:
│   │   │   ├── routing_match = "account:<sub>" → TRUE
│   │   │   ├── routing_match = "tc:<other>" → recurse (chain)
│   │   │   ├── routing_nomatch = "account:<sub>" → TRUE
│   │   │   ├── routing_nomatch = "tc:<other>" → recurse (chain)
│   │   │   ├── routing_nomatch = "vm:<id>" → FALSE (leaf)
│   │   │   ├── routing_nomatch = "sys:busy" → FALSE (leaf)
│   │   │   └── depth >= 5 → FALSE (safety limit)
│   │   │
│   │   │   Result: TRUE if ANY path reaches account:<sub>
│   │   │   routing_mode = TIME_CONDITIONED
│   │   │
│   │   └── NO (fetch failed) → routing_mode = UNREACHABLE
│   │       (misreports scenarios 5e/6e)
│
├── "sys:busy" / "sys:hangup" / etc → routing_mode = UNREACHABLE
│   └── Phone truly unreachable
│
└── Any other value → routing_mode = UNREACHABLE
```

## Frontend Display Mapping

| `routing_mode` | Sub-Account Dot | DID Routing Dot | Context Text |
|----------------|----------------|-----------------|--------------|
| `direct` | Green | Green | (none) |
| `time_conditioned` | Green | Yellow/Amber | "Active during scheduled hours" + schedule details |
| `filtered_only` | Green | Yellow/Amber | "Allowed contacts only (N contacts)" |
| `unreachable` | Red | Red | (none) |

## Test Scenarios

### Unit Tests for `_resolves_to_sub_account()`

1. Direct routing → `account:<sub>` → True
2. Direct routing wrong account → `account:other` → False
3. Voicemail routing → `vm:123` → False
4. System routing → `sys:busy` → False
5. Single TC, match resolves → True
6. Single TC, neither resolves → False
7. Chained TCs → True (via match path)
8. Deep resolution through weekday→weekend chain → True
9. Depth limit (5+ levels) → False
10. TC routing with `time_conditions=None` → False
11. TC routing with TC ID not found → False

### Integration Tests for `run_diagnostics()`

12. Scenario 1: No controls, DID→account → DIRECT, green/green
13. Scenario 3: Controls enabled, allow_all, no schedule → DIRECT, green/green
14. Scenario 4: Controls enabled, filtering only (DID→vm) → FILTERED_ONLY, green/yellow
15. Scenario 5: Controls enabled, 1 schedule (DID→tc) → TIME_CONDITIONED, green/yellow
16. Scenario 6: Controls enabled, 2 schedules (DID→tc chain) → TIME_CONDITIONED, green/yellow
17. Scenario 5e: TC routing but fetch fails → UNREACHABLE (degraded)
18. TC fetch timeout: warning logged, status reflects uncertainty

### Edge Cases

19. Empty DID list → `did_routing=None`, `is_active=False`
20. Sub-account not found → `sub_account_status=None`
21. Multiple DIDs → only first DID checked (documented limitation)

## New Anomaly Checks (Snapshot)

| Check | Severity | Description |
|-------|----------|-------------|
| `routing_config_drift` | WARNING | DID routing doesn't match what parental controls DB expects |
| `missing_filtering_rules` | WARNING | Contacts in DB lack matching CallerIDFiltering rules in VoIP.ms |
| `missing_time_conditions` | WARNING | Schedules reference TC IDs that don't exist in VoIP.ms |
| `voicemail_missing` | WARNING | Controls reference voicemail box that doesn't exist in VoIP.ms |
| `tc_schedule_mismatch` | INFO | TC hours/days differ from DB schedule configuration |

All new anomaly checks are **actionable** (except `tc_schedule_mismatch` which is INFO).
Remediation: re-push parental controls config to VoIP.ms via `POST /api/diagnostics/remediate/parental-controls-sync`.

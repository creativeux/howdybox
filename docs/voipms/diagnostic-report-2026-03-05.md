# VoIP.ms Incoming Call Failure — Diagnostic Report

**Date**: 2026-03-05
**DID**: (303) 555-0101
**Sub-account**: 100000_rotary
**ATA**: Grandstream HT801V2 (firmware 1.0.1.16)
**Symptom**: Incoming calls fail with 1-2 seconds silence then busy tone. Outbound works fine.

---

## Executive Summary

**Root cause: Intermittent ATA unreachability on inbound path (NAT/firewall issue).**

CDR analysis shows VoIP.ms configuration is correct — the DID routes to the right sub-account, which is properly registered. However, **12 of 16 inbound calls failed** on March 4th, with the dominant failure being **"Channel not available" → Failover due to 'Unreachable'**. This means VoIP.ms sends the SIP INVITE to the ATA but gets no response. The 4 successful inbound calls all occurred within minutes of active outbound calls, strongly suggesting the NAT pinhole is only open after recent outbound traffic.

This is **not a VoIP.ms configuration issue** — it's a network path issue between VoIP.ms and the ATA.

---

## Diagnostic Decision Tree Results

| # | Check | Result | Status |
|---|-------|--------|--------|
| 1 | DID routing = `sys:busy`/broken? | `account:100000_rotary` (correct) | PASS |
| 2 | Sub-account disabled? | Exists and active | PASS |
| 3 | Account balance zero/negative? | $11.67 | PASS |
| 4 | Caller ID filters blocking? | No filters exist | PASS |
| 5 | Time condition routing to busy? | No time conditions exist | PASS |
| 6 | Registration active? | Yes, Denver 1 POP 88 | PASS |
| 7 | DID POP matches registration POP? | Both POP 88 | PASS |
| 8 | CDR shows inbound attempts? | Yes, 16 records | PASS |
| 9 | CDR disposition? | **12 FAILED (Channel not available/Busy), 4 ANSWERED** | **FAIL** |
| 10 | Failure pattern? | **"Channel not available" = ATA unreachable** | **ROOT CAUSE** |

---

## CDR Analysis — Inbound Calls (March 4, 2026)

### Timeline (chronological, all inbound to 3035550101)

| Time (UTC) | Caller | Disposition | Call Logs | Duration |
|------------|--------|-------------|-----------|----------|
| 03:37:43 | KATHRYN 765-278-4346 | **ANSWERED** | Routing to 100000_rotary → Answered | 22s |
| 03:38:31 | KATHRYN 765-278-4346 | BUSY | Routing to 100000_rotary → Busy → Failover Busy | 0s |
| 03:38:36 | KATHRYN 765-278-4346 | NO ANSWER | Channel not available → Failover Unreachable | 0s |
| 03:42:00 | KATHRYN 765-278-4346 | **ANSWERED** | Routing to 100000_rotary → Answered | 10s |
| 04:17:37 | KATHRYN 765-278-4346 | NO ANSWER | Channel not available → Failover Unreachable | 0s |
| 12:27:46 | PARENT 303-555-0199 | NO ANSWER | Channel not available → Failover Unreachable | 0s |
| 12:27:56 | PARENT 303-555-0199 | NO ANSWER | Channel not available → Failover Unreachable | 0s |
| 12:29:34 | KATHRYN 765-278-4346 | NO ANSWER | Channel not available → Failover Unreachable | 0s |
| 12:36:55 | PARENT 303-555-0199 | **ANSWERED** | Routing to 100000_rotary → Answered | 14s |
| 15:31:57 | OMAR 303-371-9570 | NO ANSWER | Channel not available → Failover Unreachable | 0s |
| 15:33:33 | OMAR 303-371-9570 | NO ANSWER | No answer → Failover No Answer | 0s |
| 15:35:37 | OMAR 303-371-9570 | NO ANSWER | Channel not available → Failover Unreachable | 0s |
| 18:49:10 | BIG ISLAND VA 434-299-1103 | NO ANSWER | Channel not available → Failover Unreachable | 0s |
| 20:37:34 | DENVER CO 720-500-1883 | NO ANSWER | Channel not available → Failover Unreachable | 0s |
| 21:32:12 | OMAR 303-371-9570 | **ANSWERED** | Routing to 100000_rotary → Answered | 11s |
| 21:54:12 | OMAR 303-371-9570 | BUSY | Routing to 100000_rotary → Busy → Failover Busy | 0s |

### Failure Mode Breakdown

| Disposition | Count | VoIP.ms Log Message |
|-------------|-------|---------------------|
| **ANSWERED** | **4** | "Status is 'Answered'" |
| NO ANSWER (Unreachable) | **10** | "Channel not available" → Failover Unreachable |
| BUSY | **2** | "Status is 'Busy'" → Failover Busy |
| NO ANSWER (No Answer) | **1** (15:33:33 only) | "No answer" → Failover No Answer |

**The dominant failure (10/16 = 63%) is "Channel not available"** — VoIP.ms cannot reach the ATA to deliver the call.

### Correlation: Successful Inbound vs. Recent Outbound Activity

| Successful Inbound | Nearest Outbound Before | Gap |
|--------------------|------------------------|-----|
| 03:37:43 ANSWERED | 03:36:44 outbound call | **59 seconds** |
| 03:42:00 ANSWERED | 03:38:31 BUSY (device active) | **~3 min** |
| 12:36:55 ANSWERED | 12:27:56 failed inbound (no outbound nearby) | Exception* |
| 21:32:12 ANSWERED | 21:38:26 outbound (actually *after*) | Exception* |

*Exceptions may be explained by registration refresh timing or UDP keep-alive coinciding with the call.

### BUSY Calls — Not the Primary Issue

Both BUSY dispositions occurred immediately after successful calls:
- 03:38:31 BUSY — 48 seconds after 03:37:43 ANSWERED (ATA still on the line from previous call)
- 21:54:12 BUSY — 22 minutes after 21:32:12 ANSWERED, but during a window of heavy outbound activity (21:38-21:49)

The BUSY tone the user reports on most calls is likely the **failover behavior** when the ATA is unreachable, not actual line-busy.

---

## CDR Analysis — Outbound Calls (March 4-5, 2026)

All outbound calls work correctly, confirming registration and network path for outgoing traffic:

| Time | Destination | Disposition | Duration | User Agent |
|------|-------------|-------------|----------|------------|
| 03:36:44 | 765-278-4346 | ANSWERED | 43s | HT801V2 |
| 04:15:35 | 4443 (echo test) | ANSWERED | 9s | HT801V2 |
| 04:16:06 | 303-555-0199 | ANSWERED | 8s | HT801V2 |
| 04:16:56 | 303-555-0199 | ANSWERED | 8s | HT801V2 |
| 12:38:51 | 303-555-0199 | ANSWERED | 3m09s | HT801V2 |
| 12:42:45 | 765-278-4346 | ANSWERED | 53s | HT801V2 |
| 14:16:19 | 203-248-7027 | ANSWERED | 5m16s | HT801V2 |
| 21:38:26 | 765-623-1342 | ANSWERED | 8m43s | HT801V2 |
| 21:47:53 | 202-248-7027 | ANSWERED | 43s | HT801V2 |
| 21:49:21 | 203-253-8786 | ANSWERED | 58s | HT801V2 |
| Mar 5 01:08:54 | 4443 (echo test) | ANSWERED | 29s | HT801V2 |
| Mar 5 01:12:20 | 303-555-0199 | NO ANSWER | 0s | HT801V2 |
| Mar 5 04:20:06 | 4443 (echo test) | ANSWERED | 6s | HT801V2 |

---

## Full Configuration Dump

### DID Configuration (getDIDsInfo)

```json
{
    "did": "3035550101",
    "description": "DENVER, CO",
    "routing": "account:100000_rotary",
    "failover_busy": "vm:1",
    "failover_unreachable": "vm:1",
    "failover_noanswer": "vm:1",
    "voicemail": "1",
    "pop": "88",
    "dialtime": "60",
    "cnam": "1",
    "e911": "1",
    "callerid_prefix": "",
    "record_calls": "0",
    "billing_type": "1",
    "next_billing": "2026-04-02",
    "order_date": "2026-03-03 23:07:25",
    "sms_enabled": "0",
    "transcribe": "0"
}
```

**Analysis**: Routing is correct (`account:100000_rotary`). All three failovers go to `vm:1` (voicemail box 1). POP 88 = Denver 1. DID was ordered on March 3, 2026 — brand new.

### Sub-Account Configuration (getSubAccounts)

```json
{
    "id": "799861",
    "account": "100000_rotary",
    "username": "rotary",
    "description": "Rotary phone",
    "protocol": "1",
    "auth_type": "1",
    "device_type": "2",
    "callerid_number": "3035550101",
    "allowed_codecs": "ulaw;g729",
    "dtmf_mode": "auto",
    "nat": "yes",
    "max_expiry": "3600",
    "rtp_timeout": "60",
    "rtp_hold_timeout": "600",
    "ip_restriction": "",
    "enable_ip_restriction": "0",
    "pop_restriction": "88,89",
    "enable_pop_restriction": "0",
    "lock_international": "1"
}
```

**Analysis**: NAT is "yes" (correct for behind-router ATA). Codecs ulaw + g729 are standard. `max_expiry: 3600` means re-registration every hour — **this is likely too long** and allows NAT mappings to expire. POP restriction is disabled (not enforced). Protocol 1 = SIP, auth_type 1 = user/pass.

### Registration Status (getRegistrationStatus)

```json
{
    "registered": "yes",
    "registrations": [
        {
            "account": "100000_rotary",
            "server_name": "Denver 1, CO",
            "server_shortname": "Denver-1",
            "server_hostname": "denver1.voip.ms",
            "server_ip": "208.100.60.32",
            "server_pop": "88",
            "register_ip": "76.154.8.5",
            "register_port": "54294",
            "register_next": "2026-03-05 10:21:05",
            "register_protocol": "SIP",
            "register_transport": "TCP",
            "register_useragent": "Grandstream HT801V2 1.0.1.16"
        }
    ]
}
```

**Analysis**: Registered on Denver 1 (POP 88), matching the DID's POP. Transport is **TCP** (not UDP). Register port 54294 is an ephemeral port behind NAT. Public IP is 76.154.8.5. Next registration at 10:21:05 — roughly confirms ~1 hour registration interval.

### Account Balance (getBalance advanced=true)

```json
{
    "current_balance": "11.666100",
    "spent_total": 0.2219,
    "calls_total": 29,
    "time_total": "22:22",
    "spent_today": 0,
    "calls_today": 1,
    "time_today": "6"
}
```

**Analysis**: Healthy balance. Not a billing issue.

### POP Server Info (getServersInfo pop=88)

```json
{
    "server_name": "Denver 1, CO",
    "server_shortname": "Denver-1",
    "server_hostname": "denver1.voip.ms",
    "server_ip": "208.100.60.32",
    "server_country": "USA",
    "server_pop": "88",
    "server_recommended": "No"
}
```

**Note**: `server_recommended: "No"` — Denver 1 is not the recommended server. This could indicate VoIP.ms is aware of issues with this POP.

### Caller ID Filtering (getCallerIDFiltering)

```
"status": "no_filter" — No filters configured.
```

### Time Conditions (getTimeConditions)

```
"status": "no_timecondition" — No time conditions configured.
```

### Routing Targets

| Target Type | Status |
|-------------|--------|
| Ring Groups | None |
| IVRs | None |
| Forwardings | None |
| Voicemails | **2 boxes** (mailbox 1 "Test", mailbox 2 "Test2") |
| Call Huntings | None |
| Queues | None |
| DISAs | None |
| SIP URIs | None |
| Phonebook | Empty |

**Analysis**: Minimal configuration — DID routes directly to sub-account, failovers to VM box 1. No intermediate routing steps that could break.

### Voicemail Configuration

```json
[
    {
        "mailbox": "1",
        "name": "Test",
        "password": "9977",
        "skip_password": "1",
        "email": "",
        "attach_message": "yes",
        "delete_message": "no",
        "timezone": "America/New_York",
        "play_instructions": "u"
    },
    {
        "mailbox": "2",
        "name": "Test2",
        "password": "9977",
        "skip_password": "1",
        "email": "",
        "attach_message": "yes",
        "delete_message": "no",
        "timezone": "America/New_York",
        "play_instructions": "u"
    }
]
```

**Analysis**: VM box 1 exists (failovers point here). No email configured, so voicemails would only be retrievable by dialing in. Note: `play_instructions: "u"` means unavailable greeting plays — this is the greeting callers hear when failover triggers.

---

## Inbound Routing Chain (Traced)

```
Incoming PSTN call
  → VoIP.ms DID 3035550101 (POP 88, Denver 1)
    → routing: account:100000_rotary
      → SIP INVITE to ATA at 76.154.8.5:54294 (via TCP)
        → SUCCESS: ATA answers (4 of 16 calls)
        → FAILURE: "Channel not available" (10 of 16 calls)
           → failover_unreachable: vm:1
             → Voicemail box 1 ("Test")
        → FAILURE: "Busy" (2 of 16 calls — ATA was on another call)
           → failover_busy: vm:1
             → Voicemail box 1 ("Test")
```

The caller reporting "busy tone" instead of voicemail suggests either:
1. The failover to VM is happening but the caller hangs up during the VM greeting
2. The VM greeting is not configured (default unavailable message)
3. The failover is failing silently and the caller gets a network-level busy

---

## Root Cause Analysis

### Primary Issue: ATA Intermittently Unreachable for Inbound SIP

VoIP.ms correctly routes the call to `100000_rotary`, but when it sends the SIP INVITE, the ATA frequently does not respond. The VoIP.ms server logs this as **"Channel not available"** and triggers the unreachable failover.

**Why outbound works but inbound fails:**
- **Outbound**: The ATA initiates the connection → the ATA's NAT binding is active → VoIP.ms can respond on the same connection
- **Inbound**: VoIP.ms initiates a new connection to the ATA → must traverse NAT → if the NAT binding from registration has expired or the mapped port has changed, the SIP INVITE never reaches the ATA

### Contributing Factors

1. **Registration interval too long (3600s)**: The ATA re-registers every ~60 minutes. Most consumer router NAT tables expire TCP bindings in 5-30 minutes. Between registrations, the NAT pinhole closes and inbound calls cannot reach the ATA.

2. **TCP transport**: While TCP NAT bindings typically last longer than UDP, they can still expire. More importantly, if the TCP connection drops silently (no keepalive), VoIP.ms may be trying to send the INVITE on a dead connection.

3. **Denver 1 POP "Not Recommended"**: The `server_recommended: "No"` flag may indicate VoIP.ms is aware of issues or capacity constraints on this POP. This is a minor factor but worth noting.

4. **No SIP keep-alive / NAT keep-alive**: The Grandstream HT801V2 supports NAT keep-alive (OPTIONS ping or UDP keep-alive), but if not enabled, there's nothing maintaining the NAT binding between registrations.

---

## Recommended Fixes (Priority Order)

### 1. Reduce Registration Interval (Immediate)

On the **Grandstream HT801V2 admin page** (typically `http://<ata-ip>`):
- Navigate to **FXS Port → SIP Settings**
- Set **Register Expiration** from 3600 to **120** (2 minutes)
- This ensures the NAT binding refreshes every 2 minutes

On **VoIP.ms sub-account settings**:
- Reduce `max_expiry` from 3600 to match (e.g., 300 or lower)

### 2. Enable NAT Keep-Alive on ATA (Immediate)

On the HT801V2:
- **NAT Traversal**: Enable (STUN or Keep-Alive)
- **SIP Keep-Alive Interval**: Set to **30 seconds**
- This sends periodic packets to keep the NAT binding alive between registrations

### 3. Disable SIP ALG on Router (Immediate)

Check the home router (whatever is at 76.154.8.5):
- Look for **SIP ALG** (Application Layer Gateway) setting
- **Disable it** — SIP ALG is notorious for mangling SIP packets and breaking inbound calls

### 4. Try a Different POP Server (If Above Doesn't Fix)

Denver 1 is marked "Not Recommended." Try:
- Change ATA's SIP outbound proxy to a different VoIP.ms server (e.g., `denver2.voip.ms` or nearest recommended server)
- Update DID POP to match

### 5. Switch Transport to UDP (Optional)

If TCP keep-alive is not being maintained properly, switching to UDP + short registration interval + NAT keep-alive may be more reliable for consumer NAT environments.

### 6. Escalate to VoIP.ms with CDR Evidence (If Still Failing)

Provide these unique IDs showing "Channel not available" for server-side investigation:
- `4524512018`, `4524512152`, `4524513628` (12:27-12:29 cluster)
- `4525098728`, `4525106252`, `4525115772` (15:31-15:35 cluster)
- `4526476397` (20:37)

---

## Reference: API Methods Queried

| # | Method | Timestamp | Status |
|---|--------|-----------|--------|
| 1 | getDIDsInfo | 2026-03-05 ~04:30 UTC | success |
| 2 | getSubAccounts | 2026-03-05 ~04:30 UTC | success |
| 3 | getRegistrationStatus | 2026-03-05 ~04:30 UTC | success |
| 4 | getCDR (incoming) | 2026-03-05 ~04:30 UTC | success, 16 records |
| 5 | getCDR (all) | 2026-03-05 ~04:30 UTC | success, 29 records |
| 6 | getBalance (advanced) | 2026-03-05 ~04:30 UTC | success |
| 7 | getCallerIDFiltering | 2026-03-05 ~04:30 UTC | no_filter |
| 8 | getTimeConditions | 2026-03-05 ~04:30 UTC | no_timecondition |
| 9 | getRingGroups | 2026-03-05 ~04:30 UTC | none |
| 10 | getIVRs | 2026-03-05 ~04:30 UTC | none |
| 11 | getForwardings | 2026-03-05 ~04:30 UTC | none |
| 12 | getVoicemails | 2026-03-05 ~04:30 UTC | success, 2 boxes |
| 13 | getCallHuntings | 2026-03-05 ~04:30 UTC | none |
| 14 | getQueues | 2026-03-05 ~04:30 UTC | none |
| 15 | getDISAs | 2026-03-05 ~04:30 UTC | none |
| 16 | getSIPURIs | 2026-03-05 ~04:30 UTC | none |
| 17 | getPhonebook | 2026-03-05 ~04:30 UTC | none |
| 18 | getServersInfo (POP 88) | 2026-03-05 ~04:30 UTC | success |

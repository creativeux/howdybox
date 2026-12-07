# VoIP.ms API Reference

Consolidated developer reference for the VoIP.ms REST/JSON API. Sourced from the official API documentation PDF and project research notes.

---

## Table of Contents

1. [Authentication & Setup](#authentication--setup)
2. [Request/Response Format](#requestresponse-format)
3. [API Functions by Category](#api-functions-by-category)
   - [General](#general)
   - [Accounts](#accounts)
   - [Call Detail Records (CDR)](#call-detail-records-cdr)
   - [DIDs](#dids)
   - [Call Parking](#call-parking)
   - [Call Recordings](#call-recordings)
   - [Clients (Reseller)](#clients-reseller)
   - [Voicemail](#voicemail)
   - [SMS / MMS](#sms--mms)
   - [Fax](#fax)
   - [e911](#e911)
   - [Local Number Portability (LNP)](#local-number-portability-lnp)
4. [Routing Values](#routing-values)
5. [Error Codes](#error-codes)
6. [Hardware & Configuration Notes](#hardware--configuration-notes)
7. [Developer Notes](#developer-notes)

---

## Authentication & Setup

### API Password

The API uses a **separate password** from your portal login. To set it:

1. Log in to your VoIP.ms account
2. Go to **Main Menu > SOAP & REST/JSON API**
3. Enter a new API password (min 8 chars, must include uppercase, lowercase, number)
4. Click **Save API Password**

Allowed characters: alphanumeric and `! # $ % & / ( ) = ? * [ ] _ : . , { } + -`

### Enable API Access

1. On the same SOAP & REST/JSON API page
2. Click **Enable/Disable API** to toggle access on

### IP Whitelisting

By default, no IP address can access the API. You must whitelist your IPs:

1. On the SOAP & REST/JSON API page
2. Enter IP addresses in the **Enable IP Addresses** field
3. Click **Save IP Addresses**

Supports:
- Single IPs: `174.132.203.114`
- Multiple IPs (comma-separated): `192.168.1.1, 192.168.1.2`
- CIDR notation: `10.255.12.0/22`
- Hostnames: `device.mydomain.com`

Use `getIP` to check what IP the API sees for your requests (the only function that doesn't require IP whitelisting).

### Base URL

```
https://voip.ms/api/v1/rest.php
```

### A2P SMS Messaging

VoIP.ms supports Application-to-Person (A2P) SMS. Default limit is 100 SMS per day. Contact `messaging@voip.ms` for verification to raise limits.

---

## Request/Response Format

### Request Pattern

All API calls are HTTP GET or POST requests to the base URL with query parameters:

```
https://voip.ms/api/v1/rest.php?api_username={EMAIL}&api_password={API_PASSWORD}&method={FUNCTION_NAME}&param1=value1&param2=value2
```

### Required Parameters (All Functions)

| Parameter | Description |
|-----------|-------------|
| `api_username` | Email used to log in to VoIP.ms portal |
| `api_password` | Password created specifically for the API |
| `method` | The API function name (e.g., `getBalance`, `getCDR`) |

### Response Structure

All responses are JSON with a `status` field:

**Success:**
```json
{
    "status": "success",
    "balance": { ... }
}
```

**Error:**
```json
{
    "status": "invalid_credentials"
}
```

### Example: Get Balance

```
GET https://voip.ms/api/v1/rest.php?api_username=user@example.com&api_password=MyApiPass1&method=getBalance
```

```json
{
    "status": "success",
    "balance": {
        "current_balance": 112.192790,
        "spent_total": 21.05321,
        "calls_total": 2788,
        "time_total": "10:17:48",
        "spent_today": 0.1205,
        "calls_today": 5,
        "time_today": "10:50"
    }
}
```

---

## API Functions by Category

### General

#### getBalance

Retrieves account balance. With `advanced` parameter, also returns call statistics.

| Parameter | Required | Description |
|-----------|----------|-------------|
| `advanced` | No | Set to `true` for call statistics |

**Output fields:** `current_balance`, `spent_total`, `calls_total`, `time_total`, `spent_today`, `calls_today`, `time_today`

#### getConference

Retrieves conferences. Returns all if no parameter provided, or a specific one.

| Parameter | Required | Description |
|-----------|----------|-------------|
| `conference` | No | Conference code (e.g., `1599`) |

**Output fields:** `conference`, `name`, `description`, `max_members`, `sound_join`, `sound_leave`, `sound_has_joined`, `sound_has_left`, `sound_kicked`, `sound_muted`, `sound_unmuted`, `sound_only_person`, `sound_only_one`, `sound_there_are`, `sound_other_in_party`, `sound_place_into_conference`, `sound_get_pin`, `sound_invalid_pin`, `sound_locked`, `sound_locked_now`, `sound_unlocked_now`, `sound_error_menu`, `sound_participants_muted`, `sound_participants_unmuted`, `language`, `members`

#### getConferenceMembers

| Parameter | Required | Description |
|-----------|----------|-------------|
| `member` | No | Member profile code (e.g., `1599`) |

**Output fields:** `member`, `name`, `description`, `pin`, `announce_join_leave`, `admin`, `start_muted`, `announce_user_count`, `announce_only_user`, `moh_when_empty`, `quiet`, `announcement`, `drop_silence`, `talking_threshold`, `silence_threshold`, `talk_detection`, `jitter_buffer`

#### getConferenceRecordings

| Parameter | Required | Description |
|-----------|----------|-------------|
| `conference` | Yes | Conference ID (e.g., `5356`) |

**Output fields:** `recording`, `conference`, `duration`, `date`

#### getConferenceRecordingFile

| Parameter | Required | Description |
|-----------|----------|-------------|
| `conference` | Yes | Conference ID (e.g., `5356`) |
| `recording` | Yes | Conference Recording ID (e.g., `1543338379`) |

**Output:** Returns recording file data in Base64 format.

#### getSequences

| Parameter | Required | Description |
|-----------|----------|-------------|
| `sequence` | No | Sequence ID (e.g., `5356`) |
| `client` | No | Reseller Client ID (e.g., `561115`) |

**Output fields:** `id`, `name`, `steps` (JSON array of step objects with types: `rec`, `dtmf`, `sms`)

#### getCountries

| Parameter | Required | Description |
|-----------|----------|-------------|
| `country` | No | Country code (e.g., `CA`) |

**Output fields:** `value`, `description` (e.g., `CA` / `Canada`)

#### getIP

**No parameters.** Returns the IP the API sees for your request. This is the only function that does not require IP whitelisting.

**Output:** `ip` (e.g., `174.132.203.114`)

#### getLanguages

| Parameter | Required | Description |
|-----------|----------|-------------|
| `language` | No | Language code |

**Output fields:** `value`, `description`

#### getLocales

| Parameter | Required | Description |
|-----------|----------|-------------|
| `locale` | No | Locale code (e.g., `en-US`) |

**Output fields:** `value`, `description` (e.g., `ar-EG` / `Arabic (Egypt), modern standard`)

#### getServersInfo

| Parameter | Required | Description |
|-----------|----------|-------------|
| `server_pop` | No | POP for a specific server (e.g., `1`) |

**Output fields:** `server_name`, `server_shortname`, `server_hostname`, `server_ip`, `server_country`, `server_pop`, `server_recommended`

#### getTransactionHistory

| Parameter | Required | Description |
|-----------|----------|-------------|
| `date_from` | Yes | Start date (e.g., `2016-06-03`) |
| `date_to` | Yes | End date (e.g., `2016-06-04`) |

**Output fields:** `date`, `uniqueid`, `type`, `description`, `amount`

---

### Accounts

#### createSubAccount

Creates a new sub-account.

| Parameter | Required | Description |
|-----------|----------|-------------|
| `username` | Yes | Username (e.g., `VoIP`) |
| `protocol` | Yes | Protocol code (from `getProtocols`) |
| `description` | No | Description (e.g., `VoIP Account`) |
| `auth_type` | Yes | Auth type code (from `getAuthTypes`) |
| `password` | No | Password (for password authentication) |
| `ip` | No | IP (for IP authentication) |
| `device_type` | Yes | Device type code (from `getDeviceTypes`) |
| `callerid_number` | No | Caller ID override |
| `canada_routing` | No | Route code (from `getRoutes`) |
| `lock_international` | Yes | Lock intl code (from `getLockInternational`) |
| `international_route` | Yes | Route code (from `getRoutes`) |
| `music_on_hold` | Yes | MOH code (from `getMusicOnHold`) |
| `language` | No | Language (from `getLanguages`) |
| `allowed_codecs` | Yes | Codecs separated by semicolon (e.g., `ulaw;g729;gsm`) |
| `dtmf_mode` | Yes | DTMF mode (from `getDTMFModes`) |
| `nat` | Yes | NAT mode (from `getNAT`) |
| `sip_traffic` | No | Encrypted SIP traffic (Boolean: `1/0`) |
| `max_expiry` | No | Max expiry 60-3600 (e.g., `3000`) |
| `rtp_timeout` | No | RTP timeout 1-3600 (e.g., `60`) |
| `rtp_hold_timeout` | No | RTP hold timeout 1-3600 (e.g., `600`) |
| `ip_restriction` | No | IP addresses/netmask/hostnames, comma-separated |
| `outgoing_calls` | No | List of IP addresses/netmask/hostnames for outgoing |
| `enable_ip_restriction` | No | Boolean: `1/0` |
| `pop_restriction` | No | POP server list, comma-separated (from `getServersInfo`) |
| `enable_pop_restriction` | No | Boolean: `1/0` |
| `send_bye` | No | Send BYE on successful transfer (Boolean: `1/0`) |
| `transcribe` | No | Enable call transcription (Boolean: `1/0`) |
| `transcription_locale` | No | Locale (from `getLocales`) |
| `transcription_redaction` | No | Values: `yes`/`no` |
| `transcription_summary` | No | Values: `yes`/`no` |
| `transcription_sentiment` | No | Values: `yes`/`no` |
| `transcription_email` | No | Transcription email |
| `internal_extension` | No | Internal extension (e.g., `1` creates 101) |
| `internal_voicemail` | No | Internal voicemail (e.g., `101`) |
| `internal_dialtime` | No | Internal dial time (60 = seconds) |
| `reseller_client` | No | Reseller Account ID |
| `reseller_package` | No | Reseller Package |
| `reseller_nextbilling` | No | Next billing date (e.g., `2012-12-31`) |
| `reseller_chargesetup` | No | Charge package setup fee after save |
| `parking_lot` | No | Call parking ID (e.g., `323`) |
| `transcription_start_delay` | No | Delay seconds 0-60, increments of 5 |
| `enable_internal_cnam` | No | Enable internal CallerID |
| `internal_cnam` | No | Internal CallerID name |
| `default_e911` | No | e911 default CallerID |
| `call_pickup_behavior` | No | 1=Pick Up and Be Picked Up, 2=Can Pick Up (Can't Be Picked Up), 3=Can Be Picked Up (Can't Pick Up), 4=Disabled |
| `dialing_mode` | No | 0=Main Account Setting, 1=E164, 2=NANPA |
| `tfcarrier` | No | Toll-free carrier: -1=main settings, 0=default, 1=US, 2=Canadian |
| `internal_extension_location` | No | Location group (from `getLocations`) |

**Output:** `id`, `account`

#### delSubAccount

| Parameter | Required | Description |
|-----------|----------|-------------|
| `id` | Yes | Sub Account ID (e.g., `99785`) |

#### setSubAccount

Same parameters as `createSubAccount` but uses `id` instead of `username`:

| Parameter | Required | Description |
|-----------|----------|-------------|
| `id` | Yes | Sub Account ID |
| *(all other createSubAccount params)* | Varies | Same as create, with `auth_type`, `device_type`, `lock_international`, `international_route`, `music_on_hold`, `allowed_codecs`, `dtmf_mode`, `nat` all required |

#### getSubAccounts

| Parameter | Required | Description |
|-----------|----------|-------------|
| `account` | No | Empty (all), specific sub-account (e.g., `100000_VoIP`), or reseller client ID |

**Output fields:** `id`, `account`, `username`, `description`, `protocol`, `auth_type`, `password`, `ip`, `device_type`, `callerid_number`, `canada_routing`, `lock_international`, `international_route`, `music_on_hold`, `language`, `allowed_codecs`, `dtmf_mode`, `nat`, `sip_traffic`, `max_expiry`, `rtp_timeout`, `rtp_hold_timeout`, `ip_restriction`, `pop_restriction`, `enable_ip_restriction`, `enable_pop_restriction`, `send_bye`, `record_calls`, `internal_extension`, `internal_voicemail`, `internal_dialtime`, `reseller_client`, `reseller_package`, `reseller_nextbilling`, `transcribe`, `transcription_locale`, `transcription_redaction`, `transcription_summary`, `transcription_sentiment`, `transcription_email`, `parking_lot`, `enable_internal_cnam`, `internal_cnam`, `tfcarrier`, `default_e911`, `internal_extension_location`

#### getCallTranscriptions

| Parameter | Required | Description |
|-----------|----------|-------------|
| `account` | Yes | Account (e.g., `100001_VoIP`) |
| `date_from` | Yes | Start date (e.g., `2010-11-30`) |
| `date_to` | Yes | End date (e.g., `2010-11-30`) |
| `call_type` | No | Filter by call type (from `getCallTypes`) |

**Output fields:** `date`, `duration`, `speakers` (array), plus transcription segments with `time`, `duration`, `speaker`, `phrase`

#### getVoicemailTranscriptions

| Parameter | Required | Description |
|-----------|----------|-------------|
| `date_from` | Yes | Start date |
| `date_to` | Yes | End date |
| `mailbox` | Yes | Mailbox ID (e.g., `1001`) |
| `folder` | Yes | Folder name (e.g., `INBOX`, from `getVoicemailFolders`) |

**Output fields:** `date`, `callerid`, `duration`, `folder`, `result`

#### getAllowedCodecs

| Parameter | Required | Description |
|-----------|----------|-------------|
| `codec` | No | Codec code (e.g., `ulaw`) |

**Output:** `value`, `description` (e.g., `ulaw` / `G.711U`)

#### getAuthTypes

| Parameter | Required | Description |
|-----------|----------|-------------|
| `type` | No | Auth type code (e.g., `2`) |

**Output:** `value`, `description` (e.g., `2` / `Static IP Authentication`)

#### getDeviceTypes

| Parameter | Required | Description |
|-----------|----------|-------------|
| `device_type` | No | Device type code |

#### getDTMFModes

| Parameter | Required | Description |
|-----------|----------|-------------|
| `dtmf_mode` | No | DTMF mode code (e.g., `inband`) |

**Output:** `value`, `description` (e.g., `inband` / `INBAND`)

#### getInvoice

| Parameter | Required | Description |
|-----------|----------|-------------|
| `from` | No | Start date (e.g., `2020-11-25`) |
| `to` | No | End date (e.g., `2020-12-25`) |
| `range` | No | 1=Last Month, 2=Last 2 Months, 3=Last 3 Months, 4=Current Month, 5=Last Week, 6=Current Week |
| `type` | No | Invoice type: 0=US, 1=CAN |

**Output:** `pdf` (URL to download invoice)

#### getLockInternational

| Parameter | Required | Description |
|-----------|----------|-------------|
| `lock_international` | No | Lock intl code (e.g., `1`) |

**Output:** `value`, `description` (e.g., `1` / `International Calls Disabled`)

#### getMusicOnHold

| Parameter | Required | Description |
|-----------|----------|-------------|
| `music_on_hold` | No | MOH code (e.g., `jazz`) |

**Output fields:** `value`, `description`, `recordings`, `total`, `volume`, `sort`, `custom`

#### setMusicOnHold / delMusicOnHold

**setMusicOnHold params:** `name`, `description` (required), `volume`, `sort`

**delMusicOnHold params:** `music_on_hold` (required, name from `getMusicOnHold`)

#### getNAT

| Parameter | Required | Description |
|-----------|----------|-------------|
| `nat` | No | NAT code (e.g., `route`) |

#### getProtocols

| Parameter | Required | Description |
|-----------|----------|-------------|
| `protocol` | No | Protocol code (e.g., `3` = IAX2) |

#### getRegistrationStatus

| Parameter | Required | Description |
|-----------|----------|-------------|
| `account` | Yes | Account (e.g., `100001_VoIP`) |

**Output fields:** `registered`, `rerouted`, `from_server_pop`, plus `registrations` array with `server_name`, `server_shortname`, `server_hostname`, `server_ip`, `server_country`, `server_pop`, `register_ip`, `register_port`, `register_next`, `register_protocol`, `register_transport`

#### getReportEstimatedHoldTime

| Parameter | Required | Description |
|-----------|----------|-------------|
| `type` | No | Type code (e.g., `yes`) |

#### getRoutes

| Parameter | Required | Description |
|-----------|----------|-------------|
| `route` | No | Route code |

**Output:** `value`, `description` (e.g., `2` / `Premium`)

#### getLocations / setLocation / delLocation

Manage internal extension locations.

**setLocation:** `name` (required) - location name (e.g., `Location1`)

**delLocation:** `name` (required), `id` (required) - from `getLocations`

---

### Call Detail Records (CDR)

#### getCallAccounts

| Parameter | Required | Description |
|-----------|----------|-------------|
| `client` | No | Reseller Client ID (e.g., `561115`) |

**Output:** Array of accounts (e.g., `all` / `All Accounts`, `100000_VoIP` / `100000_VoIP`)

#### getCallBilling

**No parameters.**

**Output:** Array of billing types (e.g., `all`, `free`, `billed`)

#### getCallTypes

| Parameter | Required | Description |
|-----------|----------|-------------|
| `client` | No | Reseller Client ID |

**Output:** `all`, `outgoing`, `incoming`

#### getCDR

| Parameter | Required | Description |
|-----------|----------|-------------|
| `date_from` | Yes | Start date (e.g., `2010-11-30`) |
| `date_to` | Yes | End date (e.g., `2010-11-30`) |
| `answered` | No | Include answered calls (Boolean: `1/0`) |
| `noanswer` | No | Include no-answer calls (Boolean: `1/0`) |
| `busy` | No | Include busy calls (Boolean: `1/0`) |
| `failed` | No | Include failed calls (Boolean: `1/0`) |
| `timezone` | Yes | Timezone offset (-12 to 13) |
| `calltype` | No | Filter by call type (from `getCallTypes`) |
| `callbilling` | No | Filter by billing (from `getCallBilling`) |
| `account` | No | Filter by account (from `getCallAccounts`) |

**Output fields per CDR entry:** `date`, `callerid`, `destination`, `description`, `account`, `disposition` (ANSWERED/NOANSWER/BUSY/FAILED), `duration`, `seconds`, `rate`, `total`, `uniqueid`, `destination_type`, `call_logs`

#### getRates

| Parameter | Required | Description |
|-----------|----------|-------------|
| `package` | Yes | Package ID (e.g., `92364`) |
| `query` | Yes | Search query (e.g., `Canada`) |

**Output fields:** `destination`, `prefix`, `client_increment`, `client_rate`, `real_increment`, `real_rate`

#### getTerminationRates

Retrieves rates for a specific route (Premium, Value) and search term.

#### getResellerCDR

Same parameters as `getCDR` plus `client` (required, Reseller Client ID).

#### getResellerSMS

| Parameter | Required | Description |
|-----------|----------|-------------|
| `sms` | No | Specific SMS ID |
| `from` | No | Start date (default: today) |
| `to` | No | End date (default: today) |
| `type` | No | Boolean: 1=received, 0=sent |
| `did` | No | DID number filter |
| `contact` | No | Contact number filter |

#### getResellerMMS

Same as `getResellerSMS` plus `limit`, `timezone`, `all_messages` parameters.

---

### DIDs

#### backOrderDIDUSA

| Parameter | Required | Description |
|-----------|----------|-------------|
| `quantity` | Yes | Number of DIDs to order (e.g., `3`) |
| `state` | Yes | USA state (from `getStates`) |
| `ratecenter` | Yes | Ratecenter (from `getRateCentersUSA`) |
| `routing` | Yes | Main routing for the DID |
| `failover_busy` | No | Busy routing |
| `failover_unreachable` | No | Unreachable routing |
| `failover_noanswer` | No | No-answer routing |
| `voicemail` | No | Voicemail (e.g., `101`) |
| `pop` | Yes | POP server (e.g., `5`) |
| `dialtime` | Yes | Dial timeout in seconds (e.g., `60`) |
| `cnam` | Yes | CNAM for DID (Boolean: `1/0`) |
| `callerid_prefix` | No | CallerID prefix |
| `note` | No | Note for the DID |
| `billing_type` | Yes | 1=Per Minute, 2=Flat |
| `test` | No | Set `true` to test (no actual order) |

**Routing format:** `header:record_id` where header is: `account`, `fwd`, `vm`, `sip`, `grp`, `ivr`, `sys`, `recording`, `queue`, `cb`, `tc`, `disa`, `none`

**System (`sys`) options:**
- `hangup` — Hang up the call
- `busy` — Busy tone
- `noservice` — "Number not in service"
- `disconnected` — "Number has been disconnected"
- `dtmf` — DTMF test
- `echo` — Sound quality test

**Routing examples:**
- `account:100001_VoIP` — Route to sub-account
- `fwd:1026` — Route to forwarding entry
- `vm:101` — Route to voicemail
- `none:` — No action
- `sys:echo` — Sound quality test

#### backOrderDIDCAN

Same as `backOrderDIDUSA` but uses `province` instead of `state` (from `getProvinces`).

#### cancelDID

| Parameter | Required | Description |
|-----------|----------|-------------|
| `did` | Yes | DID to cancel (e.g., `5551234567`) |

#### connectDID

| Parameter | Required | Description |
|-----------|----------|-------------|
| `did` | Yes | DID to connect (e.g., `5551234567`) |
| `account` | Yes | Reseller sub-account (e.g., `100001_VoIP`) |
| `monthly` | Yes | Monthly fee for reseller client |
| `setup` | Yes | Setup fee |
| `minute` | Yes | Minute rate (e.g., `0.03`) |
| `next_billing` | No | Next billing date |
| `dont_charge_setup` | No | Skip setup charge (Boolean) |
| `dont_charge_monthly` | No | Skip monthly charge (Boolean) |

#### getDIDsInfo

| Parameter | Required | Description |
|-----------|----------|-------------|
| `client` | No | Empty, Reseller Client ID, or Sub Account |
| `did` | No | Specific DID number |

Returns comprehensive DID information including routing, failovers, voicemail, billing, SMS settings, and more.

#### getDIDsCAN

| Parameter | Required | Description |
|-----------|----------|-------------|
| `province` | Yes | Canadian province (from `getProvinces`) |
| `ratecenter` | No | Ratecenter (from `getRateCentersCAN`) |

**Output fields:** `did`, `ratecenter`, `province`, `province_description`, `perminute_monthly`, `perminute_minute`, `perminute_setup`, `flat_monthly`, `flat_minute`, `flat_setup`, `sms`

#### getDIDsUSA

| Parameter | Required | Description |
|-----------|----------|-------------|
| `state` | Yes | USA state (from `getStates`) |
| `ratecenter` | No | Ratecenter |

#### getDIDsInternationalGeographic / getDIDsInternationalNational / getDIDsInternationalTollFree

Retrieve international DIDs by country.

#### getDIDCountries

| Parameter | Required | Description |
|-----------|----------|-------------|
| `country_id` | No | Country ID |
| `type` | Yes | Type (from `getInternationalTypes`) |

#### getCarriers

| Parameter | Required | Description |
|-----------|----------|-------------|
| `carrier` | No | Carrier code (e.g., `2`) |

#### getDIDvPRI

Retrieves list of DIDs assigned to a VPRI.

#### getDISAs / setDISA / delDISA

Manage Direct Inward System Access entries.

#### getForwardings / setForwarding / delForwarding

Manage call forwarding entries.

#### getInternationalTypes

Types for international DIDs.

#### getIVRs / setIVR / delIVR

Manage Interactive Voice Response menus.

#### getJoinWhenEmptyTypes

Types for queue `JoinWhenEmpty` setting.

#### getMMS / getMediaMMS

Retrieve MMS messages and media files.

#### getPhonebook / setPhonebook / delPhonebook

Manage phonebook entries. Filter by name, code, or group.

#### getPhonebookGroups / setPhonebookGroup / delPhonebookGroup

Manage phonebook groups.

#### getPortability

Check if a DID number can be ported. Shows plans and rates available.

#### getRingGroups / setRingGroup / delRingGroup

Manage ring groups.

#### getRingStrategies

Ring strategy options for ring groups.

#### getSIPURIs / delSIPURI

Manage SIP URIs.

#### getSMS

| Parameter | Required | Description |
|-----------|----------|-------------|
| `sms` | No | Specific SMS ID |
| `from` | No | Start date |
| `to` | No | End date |
| `type` | No | 1=received, 0=sent |
| `did` | No | DID filter |
| `contact` | No | Contact filter |

**Output fields:** `id`, `date`, `type`, `did`, `contact`, `message`

#### setSMS / setSMS

Enable/disable SMS service for a DID, change SMS settings.

#### getStates

Retrieves list of USA states.

#### getStaticMembers / setStaticMember / delStaticMember

Manage static members in queues.

| Parameter | Required | Description |
|-----------|----------|-------------|
| `member` | Yes | Member ID |
| `queue` | Yes | Queue ID |

#### getTimeConditions / setTimeCondition / delTimeCondition

Manage time-based routing conditions.

`setTimeCondition` takes `name`, `routing_match`, `routing_nomatch`,
`starthour`, `startminute`, `endhour`, `endminute`, `weekdaystart` and
`weekdayend` (lowercase day abbreviations such as `mon`), plus
`timecondition` to update an existing one. Observed behaviour (not in the
official reference):

- Conditions are evaluated on VoIP.ms's own clock, US Eastern
  (`America/New_York`), whatever the account's timezone setting.
- Names are truncated to 15 characters.
- One condition can hold several ranges: send the six hour/day fields as
  semicolon-separated lists, one element per range. Verified live
  2026-12-07: `starthour="19;0" startminute="0;0" endhour="23;7"
  endminute="59;0" weekdaystart="mon;tue" weekdayend="fri;sat"` was accepted
  (7:00 PM–11:59 PM Mon–Fri plus 12:00 AM–7:59 AM Tue–Sat) and
  `getTimeConditions` returned the lists exactly as sent. HowdyBox pushes an
  overnight window this way (`backend/app/repositories/voipms/time_conditions.py`).
  Whether a single range's day span may wrap from Sunday to Monday is
  unverified, so HowdyBox never sends one.

#### getVoicemailSetups

| Parameter | Required | Description |
|-----------|----------|-------------|
| `voicemail_setup` | No | Voicemail setup code |

#### getVoicemailAttachmentFormats

Email attachment format options for voicemail.

#### orderDID / orderDIDInternationalGeographic / orderDIDInternationalNational / orderDIDInternationalTollFree / orderDIDVirtual / orderTollFree / orderVanity

Order new DID numbers of various types.

#### removeDIDvPRI

Remove a DID from a VPRI.

#### searchDIDsCAN / searchDIDsUSA

Search for available DIDs by province/state using search criteria.

#### searchTollFreeCanUS / searchTollFreeUSA / searchVanity

Search for toll-free and vanity numbers.

#### sendSMS

| Parameter | Required | Description |
|-----------|----------|-------------|
| `did` | Yes | Source DID number |
| `dst` | Yes | Destination number |
| `message` | Yes | Message text |

#### sendMMS

| Parameter | Required | Description |
|-----------|----------|-------------|
| `did` | Yes | Source DID |
| `dst` | Yes | Destination number |
| `message` | Yes | Message text |

#### setCallback / delCallback

Manage callback entries.

| Parameter (set) | Required | Description |
|-----------|----------|-------------|
| `callback` | No | Callback code (omit to create new) |
| `description` | Yes | Description |
| `number` | Yes | Callback number |
| `delay_before` | Yes | Delay before callback |
| `response_timeout` | Yes | Response timeout |
| `digit_timeout` | Yes | Digit timeout |
| `callerid_number` | No | CallerID for callback |

#### setCallerIDFiltering / delCallerIDFiltering / getCallerIDFiltering

Manage caller ID filtering rules.

| Parameter (get) | Required | Description |
|-----------|----------|-------------|
| `filtering` | No | Filtering ID |
| `did` | No | DID number |

**Output fields:** `filtering`, `callerid`, `did`, `routing`, `failover_unreachable`, `failover_busy`, `failover_noanswer`, `note`

#### setCallHunting / delCallHunting / getCallHuntings

Manage call hunting configurations.

**Output fields:** `callhunting`, `description`, `members`, `ring_time`, `order`

#### setDIDBillingType / setDIDInfo / setDIDPOP / setDIDRouting / setDIDVoicemail

Update various DID settings individually.

#### unconnectDID

Disconnect a DID from a Reseller Client Sub Account.

---

### Call Parking

#### getCallParking

| Parameter | Required | Description |
|-----------|----------|-------------|
| `callparking` | No | Call Parking ID (e.g., `737`) |

**Output fields:** `callparking`, `name`, `timeout`, `musiconhold`, `failover`, `language`, `destination`, `delay`, `blf_lamps`

#### setCallParking

| Parameter | Required | Description |
|-----------|----------|-------------|
| `callparking` | No | ID (omit to create new) |
| `name` | Yes | Name |
| `timeout` | Yes | Seconds before forwarding to failover |
| `music` | Yes | MOH code (from `getMusicOnHold`) |
| `failover` | Yes | Destination if unanswered: `callback`, `system:hangup`, `vm:mailbox` |
| `language` | Yes | Language (from `getLanguages`) |
| `destination` | Yes | Announce destination: `parker`, main account, or sub-accounts |
| `delay` | Yes | Seconds before announce destination receives auto-call |
| `blf_lamps` | Yes | BLF lamps count (0-10) |

**Output:** `callparking` (ID of created/updated entry)

#### delCallParking

| Parameter | Required | Description |
|-----------|----------|-------------|
| `callparking` | Yes | Call Parking ID |

---

### Call Recordings

#### getCallRecordings

| Parameter | Required | Description |
|-----------|----------|-------------|
| `account` | Yes | Account (from `getCallAccounts`) |
| `start` | No | Pagination offset |
| `length` | No | Number of records |
| `date_from` | Yes | Start date (e.g., `2018-11-01`) |
| `date_to` | Yes | End date (e.g., `2018-12-01`) |
| `call_type` | No | `all`, `incoming`, or `outgoing` |

**Output fields:** `callrecording`, `datetime`, `destination`, `type`, `subaccount`, `duration`

#### getCallRecording

| Parameter | Required | Description |
|-----------|----------|-------------|
| `account` | Yes | Account or sub-account |
| `callrecording` | Yes | Recording ID (from `getCallRecordings`) |

**Output:** Same fields as `getCallRecordings` plus `base64file` (MP3 data in Base64)

#### sendCallRecordingEmail

| Parameter | Required | Description |
|-----------|----------|-------------|
| `account` | Yes | Account |
| `email` | Yes | Destination email |
| `callrecording` | Yes | Recording ID |

**Output:** `msg` (confirmation message)

#### delCallRecording

| Parameter | Required | Description |
|-----------|----------|-------------|
| `account` | Yes | Account |
| `callrecording` | Yes | Recording ID |

---

### Clients (Reseller)

Functions for managing reseller clients. Requires a reseller account.

#### addCharge

| Parameter | Required | Description |
|-----------|----------|-------------|
| `client` | Yes | Reseller Client ID |
| `charge` | Yes | Amount to debit (e.g., `4.99`) |
| `description` | No | Charge description |
| `test` | No | Set `true` to test |

#### addPayment

| Parameter | Required | Description |
|-----------|----------|-------------|
| `client` | Yes | Reseller Client ID |
| `payment` | Yes | Amount to credit (e.g., `4.99`) |
| `description` | No | Payment description |
| `test` | No | Set `true` to test |

#### assignDIDvPRI

Assigns a Per Minute DID to a VPRI (Flat Rate DIDs can't be assigned).

#### getBalanceManagement

| Parameter | Required | Description |
|-----------|----------|-------------|
| `balance_management` | No | Management code (e.g., `1`) |

**Output:** `value`, `description` (e.g., `1` / `Hard - suspend the client`)

#### getCharges

| Parameter | Required | Description |
|-----------|----------|-------------|
| `client` | Yes | Reseller Client ID |

**Output fields:** `id`, `date`, `amount`, `description`

#### getClientPackages

| Parameter | Required | Description |
|-----------|----------|-------------|
| `client` | Yes | Reseller Client ID |

#### getClients

| Parameter | Required | Description |
|-----------|----------|-------------|
| `client` | No | Empty (all), Client ID, or client email |

**Output fields:** `client`, `email`, `password`, `company`, `firstname`, `lastname`, `address`, `city`, `state`, `country`, `zip`, `phone_number`, `balance_management`

#### getClientThreshold

| Parameter | Required | Description |
|-----------|----------|-------------|
| `client` | Yes | Client ID |

**Output:** `threshold`, `email`

#### getDeposits

| Parameter | Required | Description |
|-----------|----------|-------------|
| `client` | Yes | Client ID |

**Output fields:** `id`, `date`, `amount`, `description`

#### getPackages

| Parameter | Required | Description |
|-----------|----------|-------------|
| `package` | No | Package code (e.g., `8378`) |

**Output fields:** `package`, `name`, `markup_fixed`, `markup_percentage`, `pulse`, `international_route`, `canada_route`, `monthly_fee`, `setup_fee`, `free_minutes`

#### getResellerBalance

| Parameter | Required | Description |
|-----------|----------|-------------|
| `client` | Yes | Client ID |

**Output fields:** `current_balance`, `spent_total`, `calls_total`, `time_total`, `spent_today`, `calls_today`, `time_today`

#### setClient

| Parameter | Required | Description |
|-----------|----------|-------------|
| `client` | Yes | Client ID |
| `address` | No | Address |
| `city` | No | City |
| `state` | No | State |
| `country` | No | Country (from `getCountries`) |
| `zip` | No | Zip code |
| `phone_number` | Yes | Phone number |
| `balance_management` | No | From `getBalanceManagement` |

#### setClientThreshold

| Parameter | Required | Description |
|-----------|----------|-------------|
| `client` | Yes | Client ID |
| `threshold` | Yes | Amount 1-250 (e.g., `10`) |
| `email` | No | Notification email |

#### setConference / setConferenceMember

Manage conferences and their members with extensive sound/recording customization.

#### setSequences / delSequences

Manage call sequences (multi-step automation: recordings, DTMF, SMS).

#### signupClient

| Parameter | Required | Description |
|-----------|----------|-------------|
| `firstname` | Yes | First name |
| `lastname` | Yes | Last name |
| `company` | No | Company |
| `address` | Yes | Address |
| `city` | Yes | City |
| `state` | Yes | State |
| `country` | Yes | Country (from `getCountries`) |
| `zip` | Yes | Zip code |
| `phone_number` | Yes | Phone number |
| `email` | Yes | Email |
| `confirm_email` | Yes | Confirm email |
| `password` | Yes | Password |
| `confirm_password` | Yes | Confirm password |
| `activate` | No | Activate client (Boolean: `1/0`) |
| `balance_management` | No | From `getBalanceManagement` |

**Output:** `client` (new client ID)

---

### Voicemail

#### createVoicemail

Adds a new voicemail entry to your account.

#### delMessages

Deletes all messages in all servers from a specific voicemail.

#### delMemberFromConference

Removes a member profile from a conference.

#### delVoicemail

Deletes a specific voicemail.

#### getPlayInstructions

| Parameter | Required | Description |
|-----------|----------|-------------|
| `play_code` | No | Play instructions code |

#### getTimezones

| Parameter | Required | Description |
|-----------|----------|-------------|
| `timezone` | No | Timezone code |

#### getVoicemails

| Parameter | Required | Description |
|-----------|----------|-------------|
| `voicemail` | No | Voicemail code |

#### getVoicemailFolders

| Parameter | Required | Description |
|-----------|----------|-------------|
| `mailbox` | No | Mailbox parameter to list folders within |
| `folder` | No | Specific folder name |

#### getVoicemailMessageFile

Retrieves a voicemail message file in Base64 format.

#### getVoicemailMessages

| Parameter | Required | Description |
|-----------|----------|-------------|
| `mailbox` | No | Mailbox parameter |
| `folder` | No | Folder name |
| `date_from` | No | Start date filter |
| `date_to` | No | End date filter |

#### getVPRIs

Retrieves list of VPRIs.

#### markListenedVoicemailMessage

| Parameter | Required | Description |
|-----------|----------|-------------|
| `value` | Yes | `yes` = mark listened (move to Old), `no` = mark not-listened (move to INBOX) |

#### markUrgentVoicemailMessage

| Parameter | Required | Description |
|-----------|----------|-------------|
| `value` | Yes | `yes` = mark urgent (move to Urgent), `no` = unmark (move to INBOX) |

#### moveFolderVoicemailMessage

Move a voicemail message to a destination folder.

#### sendVoicemailEmail

Send a voicemail file to an email address.

#### setVoicemail

Updates voicemail information.

---

### SMS / MMS

Functions for managing SMS and MMS are integrated into the DID functions above. Key functions:

| Function | Description |
|----------|-------------|
| `getSMS` | Retrieve SMS messages by date range, type, DID, contact |
| `sendSMS` | Send an SMS to a destination number |
| `sendMMS` | Send an MMS to a destination number |
| `getMMS` | Retrieve MMS messages |
| `getMediaMMS` | Retrieve media files from MMS |
| `setSMS` | Enable/disable SMS for a DID, change settings |
| `deleteSMS` | Delete a specific SMS |
| `deleteMMS` | Delete a specific MMS |
| `getResellerSMS` | Reseller: get client SMS messages |
| `getResellerMMS` | Reseller: get client MMS messages |

---

### Fax

| Function | Description |
|----------|-------------|
| `connectFAX` | Connect FAX DID to reseller client sub-account |
| `unconnectFAX` | Disconnect FAX DID from reseller client |
| `cancelFaxNumber` | Delete a fax number |
| `deleteFaxMessage` | Delete a fax message |
| `delEmailToFax` | Delete an "Email to Fax" configuration |
| `delFaxFolder` | Delete a fax folder |
| `getBackOrders` | List backorder DIDs |
| `getFaxProvinces` | List Canadian fax provinces |
| `getFaxStates` | List American fax states |
| `getFaxRateCentersCAN` | Canadian ratecenters by province |
| `getFaxRateCentersUSA` | USA ratecenters by state |
| `getFaxNumbersInfo` | List fax numbers |
| `getFaxNumbersPortability` | Check if fax number can be ported |
| `getFaxMessages` | List fax messages (filter by ID) |
| `getFaxMessagePDF` | Get Base64 PDF of a fax message |
| `getFaxFolders` | List fax folders |
| `getEmailToFax` | List "Email to Fax" configurations |
| `mailFaxMessagePDF` | Send fax as PDF to email |
| `moveFaxMessage` | Move fax to different folder |
| `orderFaxNumber` | Order a new fax number |
| `setFaxFolder` | Create/update fax folder |
| `setEmailToFax` | Create/update "Email to Fax" config |
| `searchFaxAreaCodeCAN` | Search Canadian ratecenters by area code |
| `searchFaxAreaCodeUSA` | Search USA ratecenters by area code |
| `setFaxNumberInfo` | Update fax number information |
| `setFaxNumberEmail` | Update fax number email config |
| `setFaxNumberURLCallback` | Update fax number URL callback |
| `sendFaxMessage` | Send a fax to a destination number |

---

### e911

| Function | Description |
|----------|-------------|
| `e911AddressTypes` | List e911 address types (or specific by code) |
| `e911Cancel` | Cancel e911 service from a DID |
| `e911Info` | Get e911 info for a specific DID |
| `e911Provision` | Subscribe DID to e911 emergency services |
| `e911ProvisionManually` | Subscribe with manual validation by VoIP.ms staff |
| `e911Update` | Update e911 information |
| `e911Validate` | Validate e911 info to start subscription |

Observed behaviour (verified against the live API, 2026-12-06):

- `e911Info` returns `{status: "success", info: [{did, full_name, street_number, street_name, address_type, address_number, city, state, zip_code, country, language, email, other_info}]}` for a number with an address, and the error status `e911_disable` for one without. There is no validation status in the response.
- `e911AddressTypes` returns unit types by name (`Apartment`, `Building`, `Suite`, `Unit`, …); `value` and `description` are the same word, and `e911Info` reports the type by that word. `address_number` is the unit number. There is no type for a house: `e911Validate` and `e911Update` accept an address with no `address_type` (omitted or blank), and the update leaves the type on file blank (observed 2026-12-06). A blank `address_number` is accepted too.
- `e911Update` accepts the same address fields as `e911Provision` (`full_name`, `street_number`, `street_name`, `address_type`, `city`, `state`, `zip_code`, `country`, `language`, `email`) and answers `{status: "success"}`. Re-saving an unchanged address is accepted.

**Important:** Without E911 configured, dialing 911 results in a busy signal. VoIP.ms charges **$75 per 911 attempt** without E911 enabled. E911 costs $1.50 setup + $1.50/month.

---

### Local Number Portability (LNP)

| Function | Description |
|----------|-------------|
| `getLNPDetails` | Retrieve details of a portability process |
| `getLNPAttachList` | List invoice/attachment files from a portability process |
| `getLNPAttach` | Retrieve details of an attached invoice |

---

## Routing Values

Routing parameters (`routing`, `failover_busy`, `failover_unreachable`, `failover_noanswer`) use the format `header:record_id`:

| Header | Description | How to Get ID |
|--------|-------------|---------------|
| `account` | Route to sub-account | `getSubAccounts` |
| `fwd` | Route to forwarding entry | `getForwardings` or create with `setForwarding` |
| `vm` | Route to voicemail | `getVoicemails` |
| `sip` | Route to SIP URI | `getSIPURIs` |
| `grp` | Route to ring group | `getRingGroups` |
| `ivr` | Route to IVR | `getIVRs` |
| `sys` | System sound/action | See options below |
| `recording` | Route to recording | N/A |
| `queue` | Route to queue | N/A |
| `cb` | Route to callback | `getCallbacks` |
| `tc` | Route to time condition | `getTimeConditions` |
| `disa` | Route to DISA | `getDISAs` |
| `none` | No action | N/A |

**System (`sys`) options:** `hangup`, `busy`, `noservice`, `disconnected`, `dtmf`, `echo`

---

## Error Codes

All API functions return a `status` field. On success: `"success"`. On failure: an error code string.

### General Errors

| Error Code | Description |
|------------|-------------|
| `api_not_enabled` | API has not been enabled or has been disabled |
| `api_limit_exceeded` | API requests limit per minute has been reached |
| `ip_not_enabled` | This IP is not enabled for API use |
| `invalid_credentials` | Username or password is incorrect |
| `missing_credentials` | Username or password was not provided |
| `missing_method` | Method must be provided when using REST/JSON API |
| `method_maintenance` | This API method is under maintenance |
| `non_sufficient_funds` | Your account does not have sufficient funds |

### Account/DID Errors

| Error Code | Description |
|------------|-------------|
| `account_with_dids` | The account has DIDs assigned to it |
| `did_in_use` | DID number is already in use |
| `did_limit_reached` | Maximum DID numbers reached for your account type |
| `no_did` | There are no DIDs |
| `no_account` | There are no accounts |
| `used_extension` | You already have a subaccount using this extension |
| `used_extension_in_location` | Subaccount using extension in this location |
| `used_username` | You already have a subaccount using this username |
| `used_ip` | Another customer is using this IP address |
| `used_number` | You already have a record with this number |
| `used_email` | You already have an entry with this email |
| `used_name` | You already have an entry using this name |
| `used_password` | This password has been used previously by this account |
| `weak_password` | This password is too weak or too common |
| `repeated_ip` | You already have a subaccount using this IP and protocol |
| `reserved_ip` | This is a reserved IP used by VoIP.ms or other companies |

### Conference Errors

| Error Code | Description |
|------------|-------------|
| `can_have_only_one_profile_without_pin` | Conference can only have one profile member without PIN |
| `conference_member_relation_not_found` | No relation between profile member and conference |
| `no_conference` | There are no conferences |
| `members_exceeded` | Reached maximum allowed entries for the phonebook |
| `member_already_included` | The member has been included already |

### Call/Recording Errors

| Error Code | Description |
|------------|-------------|
| `no_cdr` | No CDR entries for the filter |
| `no_callstatus` | Must set to "1": answered, noanswer, busy, failed |
| `no_callparking` | There are no call parking entries |
| `no_callhunting` | There are no call huntings |
| `no_callback` | There are not callbacks |
| `recording_in_use_caller_id_filtering` | Recording has a CallerID filtering using it |
| `recording_in_use_caller_timecondition` | Recording has a time condition using it |
| `recording_in_use_did` | Recording has a DID using it |
| `recording_in_use_ivr` | Recording has an IVR using it |
| `recording_in_use_queue` | Recording has a calling queue using it |

### SMS/Fax Errors

| Error Code | Description |
|------------|-------------|
| `no_sms` | There are no SMS messages |
| `sms_toolong` | SMS message exceeds 160 characters |
| `sms_failed` | The SMS message was not sent |
| `sms_wait_message` | SMS not enabled/disabled for this DID, wait a minute |
| `sms_apply_regulations` | Not updated due to SMS regulations |
| `message_empty` | The SMS message is empty |
| `limit_reached` | Maximum messages per day reached (SMS or Fax) |
| `sent_fail` | The fax message wasn't sent |
| `no_message` | There are no fax messages |
| `no_messages` | There are no voicemail messages |
| `moving_fail` | The fax message was not moved |
| `no_numbers` | There are no fax numbers |

### Validation Errors (Selection)

All `invalid_*` errors indicate a parameter value is invalid. All `missing_*` errors indicate a required parameter was not provided. Common examples:

| Error Code | Description |
|------------|-------------|
| `invalid_date` | Date format must be: `yyyy-mm-dd` |
| `invalid_datetime` | Datetime format must be: `yyyy-mm-dd hh:mm:ss` |
| `invalid_daterange` | Date range should be 92 days or less |
| `invalid_date_from` | The "From" date should be prior to the "To" date |
| `invalid_billingtype` | Allowed values: 1=PerMinute, 2=Flat |
| `invalid_allowedcodecs` | Invalid format. Values: `ulaw;g729;gsm;all` |
| `invalid_country` | Must be ISO 3166-1 alpha-2 (e.g., `US`, `CA`) |
| `invalid_extensions` | Cannot be: 098, 211, 311, 411, 4443, 4444, 4747, 511, 711, 811, 822, 911, 988 |
| `invalid_extension_length` | Extensions should not contain more than 5 digits |
| `invalid_extension_prefix` | Extensions cannot start with: 068, 097 |
| `invalid_password_lessthan_8characters_long` | Password must be at least 8 characters |
| `invalid_password_missing_lowercase` | Missing lowercase character |
| `invalid_password_missing_number` | Missing a number |
| `invalid_password_missing_uppercase` | Missing uppercase character |
| `invalid_timezone` | Must be numeric. Values from `getTimezones` |
| `invalid_max_expiry` | Must be between 60 and 3600 seconds |
| `invalid_rtp_timeout` | Must be between 1 and 3600 seconds |
| `invalid_rtp_hold_timeout` | Must be between 1 and 3600 seconds |
| `rtp_timeout_greater_than_rtp_hold_timeout` | RTP timeout can't exceed RTP hold timeout |
| `invalid_threshold` | Threshold amount should be between 1 and 250 |
| `invalid_invoice_type` | Possible values: 0=US, 1=CAN |

### Resource Conflict Errors

| Error Code | Description |
|------------|-------------|
| `duplicated_name` | There is already another entry with this name |
| `duplicated_pin` | The given PIN has been duplicated |
| `same_did_billingtype` | Billing type provided and DID billing type are the same |
| `sipuri_in_phonebook` | SIP URI can't be deleted, it is mapped in the phonebook |
| `no_change_billingtype` | Impossible to change DID billing plan |
| `Unable_to_purchase` | Unable to purchase DIDs |
| `unavailable_info` | The information requested is unavailable at this moment |
| `unsifficient_stock` | Not sufficient stock to complete the order |
| `order_failed` | The order wasn't completed |
| `cancel_failed` | The cancellation wasn't completed |
| `problem_sending_mail` | There was a problem sending an email |
| `provider_outofservice` | One of our providers is out of service |
| `tls_error` | There was a TLS error, please try later |
| `no_base64file` | File not encoded in base64 |

### E911 Errors

| Error Code | Description |
|------------|-------------|
| `e911_disabled` | DID e911 service is not enabled |
| `location_already_exists` | A location with this name already exists |
| `location_linked_to_subaccount` | Location is in use by sub accounts and cannot be deleted |
| `location_not_found` | The specified location could not be found |

### Phonebook/Other Limits

| Error Code | Description |
|------------|-------------|
| `max_phonebook` | Account limited to 8 SIP, IAX or SIP URI members |
| `name_toolong` | Name exceeds character size limit |
| `note_toolong` | Note exceeds character size limit |
| `mismatch_email_confirm` | Email confirm does not match email |
| `mismatch_password_confirm` | Password confirm does not match password |
| `missing_account` | Account was not provided |

---

## Hardware & Configuration Notes

Condensed from project research on connecting a vintage Western Electric Model 500 rotary phone to VoIP.ms.

### Equipment Stack

| Component | Model | Cost | Purpose |
|-----------|-------|------|---------|
| ATA (Analog Telephone Adapter) | Grandstream HT801 | ~$30 | Converts SIP/RTP to analog |
| Pulse-to-Tone Converter | DialGizmo | ~$35 | Converts rotary pulse to DTMF |
| Adapter | 4-Prong to RJ11 | ~$8 | Connects vintage phone to RJ11 |
| VoIP Service | VoIP.ms | $15 deposit | Pay-as-you-go |

### Signal Flow

```
VoIP.ms Cloud <--SIP/RTP--> HT801 <--Analog--> DialGizmo <--Pulse--> Rotary Phone
```

### VoIP.ms Sub-Account Setup

| Setting | Value |
|---------|-------|
| Device Type | ATA device, IP Phone or Softphone |
| Protocol | SIP |
| Dialing Mode | NANPA |
| Codecs | G.711U (primary), G.729a (optional backup) |

### Grandstream HT801 FXS Port Config

| Setting | Value |
|---------|-------|
| Primary SIP Server | `[city].voip.ms` (e.g., `denver.voip.ms`) |
| SIP User ID | `[account]_[subaccount]` |
| Authenticate Password | Sub-account password |
| NAT Traversal | Keep-Alive |
| Use Random SIP/RTP Port | Yes |
| STUN Server | `stun.voip.ms` |

### POP Servers

Format: `[city].voip.ms` — choose geographically closest. Examples: `denver.voip.ms`, `chicago.voip.ms`, `newyork.voip.ms`, `losangeles.voip.ms`, `seattle.voip.ms`

### Ports

- **SIP signaling:** UDP 5060
- **RTP audio:** UDP 10000-20000

### Billing Summary

| Item | Cost |
|------|------|
| Outbound calls | $0.01/min |
| Inbound calls | $0.009/min |
| Billing increment | 6 seconds |
| DID monthly | $0.85 |
| E911 monthly | $1.50 |
| E911 setup | $1.50 |
| Estimated monthly total | ~$3-4 |

### Test Numbers (Free)

| Number | Purpose |
|--------|---------|
| `4443` | Echo test (hear your voice repeated) |
| `4441` | Speaking clock (current time) |

### Common Troubleshooting

| Issue | Cause | Fix |
|-------|-------|-----|
| Busy signal on all calls | Stale SIP registration | Reboot HT801; enable auto-reboot at 3-4 AM |
| One-way audio | NAT/firewall blocking RTP | Enable STUN (`stun.voip.ms`), random ports, Keep-Alive |
| No dial tone | Registration failed | Check credentials, try different POP server |
| HT801 login fails (V2) | New default password scheme | Check sticker on bottom of device |

---

## Developer Notes

### API Method
- **GET only** for REST/JSON. POST requests return SOAP/XML responses.

### .env Gotchas
- Shell `source .env` + variable expansion is unreliable with special characters in passwords (e.g., `@` in emails gets mangled)
- Always use `curl --data-urlencode` instead of inline variable substitution in URLs
- For scripts/code, use a proper dotenv parser (e.g., `python-dotenv`, node `dotenv`) rather than shell sourcing

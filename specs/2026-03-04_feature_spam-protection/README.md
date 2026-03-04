# Feature: Spam & Robocall Protection

**Date**: 2026-03-04
**Status**: Captured — awaiting full spec

## Context

When a new DID (phone number) is provisioned, it will immediately start receiving robocalls and spam. This is especially important to address for a product targeting kids — an unfiltered phone defeats the purpose of parental controls.

This feature is a follow-on step in the new phone number setup flow.

## Three Layers of Protection

### 1. National Do Not Call Registry (Manual Step)
- **What**: Guide the parent to register the new number at [donotcall.gov](https://www.donotcall.gov/)
- **How**: Prompted as a setup step after DID provisioning, with clear instructions
- **Limitation**: Takes up to 31 days to take effect; only stops legitimate telemarketers, not illegal robocallers
- **Implementation**: Instructional step in the setup wizard (no API — registration must be done by the phone owner)

### 2. VoIP.ms Caller ID Filtering (API-Driven)
- **What**: Use VoIP.ms's built-in call filtering to block or whitelist numbers
- **How**: `setCallerIDFiltering` / `getCallerIDFiltering` API functions
- **Capabilities**: Route calls based on CallerID — block specific numbers, route unknown callers to voicemail, whitelist-only mode
- **Implementation**: Integrated into the parental controls UI; whitelist-only mode is the strongest option (only approved contacts ring through, all others are rejected or sent to voicemail)

### 3. Nomorobo Integration (Automated)
- **What**: [Nomorobo](https://www.nomorobo.com/) is a robocall blocking service that maintains a real-time database of known spam numbers
- **How**: Nomorobo has an API integration — needs further research on availability, pricing, and VoIP.ms compatibility
- **Capabilities**: Automatically identifies and blocks known robocallers/spammers without requiring manual management
- **Implementation**: TBD — research API access, pricing tiers, and whether it can be applied at the VoIP.ms routing level or needs application-level filtering

## Open Questions

- [ ] Does Nomorobo's API support VoIP.ms directly, or do we need to implement filtering at our application layer?
- [ ] What is Nomorobo's API pricing model?
- [ ] Should whitelist-only mode be the default for kid phones? (Likely yes — it's the safest option and aligns with Tin Can's model)
- [ ] How do we handle calls from numbers not in the whitelist? Options: silent reject, voicemail, parent notification
- [ ] Should we support a "trusted caller" tier (e.g., grandparents ring through, unknown goes to voicemail, blocked numbers are rejected)?

## Session Log

- 2026-03-04: Initial capture from user conversation. Three-layer approach identified.

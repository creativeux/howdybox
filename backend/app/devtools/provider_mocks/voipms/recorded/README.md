# Recorded VoIP.ms reply shapes

What VoIP.ms really answers, for the mock's fidelity test
(`tests/provider_mocks/voipms/test_recorded.py`). Each file has the keys and
JSON value types of a real reply; **every value is replaced** by an example
(`"example"`, `0`, `0.0`, or the 555 number `7205550100`), so nothing from a
real account is kept. A test refuses any ten-digit number here that is not a
555 number.

Recorded 2026-12-10 with read-only `get*` calls only. The status-only files
(`*-none.json`, `getCDR-invalid-date.json`) keep VoIP.ms's own status.
`e911Info.json` comes from the documented reply
(`docs/voipms/voipms-api-reference.md`), not a recording: `e911Info` is not a
`get*` method.

To re-record, capture shapes with read-only calls (never writes) and replace
values the same way; never commit a real value.

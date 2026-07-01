# Specification — Provider-Scoped Rollout, Wave 3a (parental controls)

Part of `specs/2026-06-29_feature_providerScopedRollout/` (see `plan.md`).
Wave 3 is the giants, split into two PRs; this is **3a: parental controls**.
Wave 3b (wizard) is a separate spec/PR.

## Overview

`ParentalControlsService(session, client)` (~950 lines) owns a `VoipMsClient`
and performs all the VoIP.ms write choreography (DID routing, time conditions,
CallerID filtering, sub-account lock-international, voicemail). The DB
`ParentalControlsRepository` is a genuine DB repository (no client) and **stays
unchanged**. This wave extracts a **new provider-scoped repository** that owns
the client, and makes the service provider-free.

**Design decision (chosen): thin commands.** The provider repository exposes one
intent-named command per VoIP.ms operation (plus a `resolve_sub_account`
composite lookup). The service keeps its orchestration, routing-string
construction (`account:` / `tc:` / `vm:`), timezone→reference-clock conversion,
transaction management, and DB round-trips. This preserves the intricate,
safety-critical, well-tested routing logic in place (lower regression risk) at
the cost of the service still *encoding* provider routing strings — an accepted
encoding leak, not a type leak (no `VoipMs*` types, no `client.` in the service).

**Behavior-preserving only.** No `/api/v1/phones/{did}/...` contract, response, or
routing-behavior change. Existing PC service/router tests are the regression
oracle and must pass (allowing for construction/wiring edits).

### Bonus: clears the Wave 2 transitional exception

Because the PC service becomes provider-free and its provider failures surface as
`ProviderLookupError`, `services/remediation.py::sync_parental_controls` can drop
its transitional raw `VoipMsError`/`httpx` catch (introduced in Wave 2) and catch
only `ProviderLookupError`. This wave completes that cleanup.

---

## Target design

### 1. Contract — `ParentalControlsProviderRepository` (ABC)

New ABC in `repositories/protocols.py`. Named to distinguish it from the DB
`ParentalControlsRepository`. Command surface (thin wrappers + one composite),
each owning its client call(s), translating responses to plain values/domain
types, and raising `ProviderLookupError` on provider failure:

- `resolve_sub_account(did) -> tuple[str, SubAccountConfig]` — composite:
  `get_dids_info` + (fast path `account:` lookup, else fallback match by
  `callerid_number`). Raises `ValueError` if the DID/sub-account can't be found
  (unchanged domain behavior). `SubAccountConfig` is the opaque config the
  service shuttles to `set_lock_international` (kept as a typed alias for the
  provider config dict; the service does not read its fields).
- `get_sub_account_config(account) -> SubAccountConfig` — for the standalone
  lock-international path (preserves call counts vs. re-resolving).
- `apply_did_routing(did, routing) -> None` — `set_did_routing`.
- `set_lock_international(config, lock) -> None` — owns the full-replace param
  build (excluding `account`/`username`, mirroring remediation's
  `_EXCLUDED_FIELDS`) + `set_sub_account`.
- `list_voicemails() -> list[VoicemailOption]` and
  `create_voicemail(digits, name, password) -> None`.
- `set_caller_id_filter(callerid, did, routing, note) -> str` — returns the new
  `filtering` id.
- `delete_caller_id_filter(filtering_id) -> None`.
- `create_time_condition(name, routing_match, routing_nomatch, *, starthour,
  startminute, endhour, endminute, weekdaystart, weekdayend) -> str` — returns
  the new `timecondition` id.
- `delete_time_condition(tc_id) -> None`.
- `close() -> None`.

`VoipMsParentalControlsRepository(client)` implements it. Concrete provider
response shapes (`VoipMs*`) appear only here.

### 2. Service — `ParentalControlsService(session, provider)`

- Constructor takes `(session, provider: ParentalControlsProviderRepository)`;
  keeps building the **DB** `ParentalControlsRepository(session)` internally.
  Drops the `VoipMsClient` import.
- Every `self._client.<op>(...)` becomes `self._provider.<command>(...)`; the
  returned ids (`result.filtering`, `result.timecondition`) become the command
  return values.
- **Unchanged and staying in the service**: all orchestration and the pure
  helpers `_no_schedule_routing`, `_nomatch_routing`, `_tc_name`, `_tc_hours`,
  `_weekday_params`, `_parse_time`/`_format_time`, `_contact_routing`,
  `_entry_tc_routing`, `_refresh_contact_filters`,
  `_update_did_routing_for_schedules`, and `ScheduleWrapsMidnightError`. These
  are HowdyBox business logic (incl. provider-string encoding, accepted).
- **Transaction management stays in the service**: each public method keeps its
  `try/except Exception → self._session.rollback(); raise` wrapper and
  `self._session.commit()`. The provider commands are individual VoIP.ms calls;
  the service owns the DB transaction that spans DB-repo writes + provider
  commands (unchanged — VoIP.ms has no transaction to preserve).
- `close()` → `self._provider.close()`.
- Leak gate: `rg "VoipMs|client\.| timezone=" services/parental_controls.py`
  empty (the `timezone=` here is the DB field/`controls.timezone`, not a VoIP.ms
  arg — grep for the provider arg form specifically).

### 3. Router / DI — `routers/parental_controls.py`

- The `parental_controls_service` context manager builds
  `ParentalControlsService(session, VoipMsParentalControlsRepository(client))` and
  maps `ProviderLookupError` → the **existing** statuses/details (timeout→504,
  unreachable/upstream→502 "Unable to configure phone restrictions"). Domain
  errors (`NotConfiguredError`, `AlreadyEnabledError`, `MultipleVoicemailsError`,
  etc.) mapping is unchanged.
- The Wave-1 `line_directory_service` context manager (same file) is untouched.

### 4. Cross-file wiring (remediation, injected PC service)

- `routers/diagnostics.py` sync endpoint: build
  `ParentalControlsService(session, VoipMsParentalControlsRepository(client))`.
- `services/remediation.py::sync_parental_controls`: catch only
  `ProviderLookupError` (+ `NotConfiguredError`); **drop** the transitional
  `VoipMsError`/`httpx` import and catch. Update the standard's migration note to
  remove the transitional-exception paragraph.

---

## Error handling

- Provider failures → `ProviderLookupError(kind)` at the repository boundary.
- `ValueError` (DID/sub-account not found, invalid contact id, unsupported
  timezone, duplicate schedule type) stays a service/validation concern and maps
  as today (404/400 at the router).
- Domain exceptions (`NotConfiguredError`, `Already*Error`,
  `MultipleVoicemailsError`, `DuplicateContactError`, `ScheduleWrapsMidnightError`)
  are unchanged and still raised by the service.
- The service's broad `except Exception: rollback; raise` stays — it must catch
  `ProviderLookupError` too (it does, as a subclass of `Exception`) so a
  mid-choreography provider failure still rolls back the DB before propagating.

## Preservation notes / risks

- **Call sequence + counts unchanged.** Each command wraps exactly the client
  call(s) it replaces; `resolve_sub_account` reproduces the get_dids→(fast/fallback)
  sequence; `set_lock_international` reuses the passed config (no extra fetch);
  the standalone lock path fetches once via `get_sub_account_config`. Verify no
  extra VoIP.ms call is introduced on any path.
- **del-before-set ordering, TC chaining, 15-char names, tz conversion** all stay
  in the service exactly as-is (only the client calls are swapped for commands).
- **Rollback story preserved** (this wave does not change it — the "VoIP.ms may
  be partially modified" warning and re-raise remain).
- Highest-risk methods: `enable_controls`, `set_schedules`,
  `_update_did_routing_for_schedules` (the 2-schedule chaining). Lean hardest on
  the existing tests here.

## Test plan (QA)

- **New** `test_voipms_parental_controls_repository.py`: mock `VoipMsClient`;
  assert each command's request translation and return value (filtering id / tc
  id), `resolve_sub_account` fast-path + fallback + not-found `ValueError`,
  `set_lock_international` param exclusion, and `ProviderLookupError` translation.
  Protocol conformance (subclasses ABC).
- **Rewrite** `test_parental_controls_service.py`: inject a
  `FakeParentalControlsProviderRepository` (records commands, returns canned
  ids) instead of a mocked client; assert the orchestration, routing strings,
  TC chaining, contact-filter refresh, rollback-on-failure, and the domain-error
  paths — no VoIP.ms mocking. This is the bulk of the work; preserve every
  existing behavioral assertion, re-expressed against the fake.
- **`test_parental_controls_router.py`**: passes with the context-manager rewire;
  provider-error mapping now driven by `ProviderLookupError`.
- **DB** `test_parental_controls_repository.py`: unchanged (DB repo untouched).
- **Remediation**: `test_remediation_service.py` sync tests — the provider-error
  cases now inject `ProviderLookupError` (drop the raw-exception parametrization
  that represented the unconverted collaborator).
- **Leak gate** + full `pytest` + `ruff` green.

## Standard / docs

- `backend-layered-architecture.md`: migration note — parental controls done
  (wizard remains); **remove** the transitional-exception paragraph.
- Optionally note the "thin command" boundary as an accepted variant (service may
  still encode provider routing strings when the full choreography is left in the
  service for risk reasons).

## Acceptance

- New `VoipMsParentalControlsRepository` owns the client; `ParentalControlsService`
  is provider-type-free and depends on the provider ABC + the DB repo.
- All PC endpoints byte-identical; provider call sequences unchanged.
- Remediation transitional exception cleared.
- Full quality gate green.

## Handoff

`/glados:implement-feature` on `feat/provider-scoped-wave3-parental-controls`,
one PR. Then Wave 3b (wizard).
